import contextlib
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import tempfile
import time
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import release
import sync_release as sync


def item(tag, **files):
    assets = [dict(name=k, state="uploaded", size=len(v), digest="sha256:"+hashlib.sha256(v).hexdigest())
              for k, v in files.items()]
    return dict(tag_name=tag, assets=assets, prerelease=tag.startswith("site-"),
                body="课程更新", published_at="2026-12-29T16:30:00Z", draft=False)


class Host(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.files = {}
        self.mock(sync, "ROOT", self.root)
        self.mock(sync, "urlopen", side_effect=self.open_asset)
        if os.name == "nt":
            # Windows without Developer Mode cannot create directory symlinks.
            self.mock(sync, "switch", side_effect=self.copy_snapshot)

    def mock(self, *args, **kwargs):
        mock = patch.object(*args, **kwargs)
        self.addCleanup(mock.stop)
        return mock.start()

    def test_watch_retries_then_resumes_normal_period(self):
        attempt = self.mock(sync, "run_once", side_effect=[TimeoutError("private"), 1, 0])
        sleep = self.mock(sync.time, "sleep", side_effect=[None, None, KeyboardInterrupt])
        with contextlib.redirect_stderr(io.StringIO()) as errors, self.assertRaises(KeyboardInterrupt):
            sync.main(["watch"])
        self.assertNotIn("private", errors.getvalue())
        self.assertEqual(attempt.call_count, 3)
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [60, 60, 900])

    def test_health_requires_recent_success(self):
        self.assertEqual(sync.main(["health"]), 1)
        marker = self.root / ".last-success"
        marker.touch()
        self.assertEqual(sync.main(["health"]), 0)
        expired = time.time() - 3600
        os.utime(marker, (expired, expired))
        self.assertEqual(sync.main(["health"]), 1)

    def test_offline_bundle_needs_only_website(self):
        seed = self.root / "seed"
        seed.mkdir()
        items = [self.site("site-2-1"), self.android(9)]
        (seed / "website.zip").write_bytes(self.files["website.zip"])
        self.assertEqual(sync.sync(items, seed), 0)
        self.assertTrue((self.root / "website/index.html").exists())
        self.assertFalse((self.root / "downloads").exists())
        sync.urlopen.assert_not_called()

    def test_network_retries_are_bounded(self):
        sleep = self.mock(sync.time, "sleep")
        sync.urlopen.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError):
            list(sync.releases())
        self.assertEqual(sync.urlopen.call_count, 4)
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [1, 2, 4])

    def copy_snapshot(self, channel, target):
        shutil.copytree(target, self.root / channel, dirs_exist_ok=True)

    def open_asset(self, url, timeout):
        response = io.BytesIO(self.files[url.split("/")[-1]])
        response.geturl = lambda: url
        return response

    def site(self, tag):
        archive = io.BytesIO()
        release.build_site(archive)
        files = {"website.zip": archive.getvalue()}
        self.files.update(files)
        return item(tag, **files)

    def android(self, code):
        name = f"Solve-0.6.0-{code}.apk"
        content = f"Synthetic APK {code}".encode()
        checksum = hashlib.sha256(content).hexdigest()
        files = {name: content, name+".sha256": f"{checksum}  {name}\n".encode()}
        self.files.update(files)
        return item(f"android-v0.6.0-{code}", **files)

    def test_site_switch_pin_and_resume(self):
        sync.sync_site([self.site("site-2-1")])
        sync.sync_site([self.site("site-10-1")])
        self.assertTrue((self.root / "website/download/index.html").exists())
        sync.rollback("site-2-1")
        if os.name != "nt":
            self.assertEqual((self.root / "website").resolve().name, "site-2-1")
        sync.sync_site([self.site("site-11-1")])
        self.assertFalse((self.root / "sites/site-11-1").exists())
        (self.root / "website.paused").unlink()
        sync.sync_site([self.site("site-11-1")])
        self.assertTrue((self.root / "sites/site-11-1").exists())
        with self.assertRaises(ValueError):
            sync.rollback("../../sites")

    def test_version_cache_uses_designated_latest_and_only_public_metadata(self):
        latest = self.android(9)
        latest["assets"][0]["browser_download_url"] = "https://untrusted.invalid"
        api = self.mock(sync, "release_api", return_value=latest)
        (self.root / "website.paused").touch()
        sync.cache_releases([self.android(10), latest, self.site("site-1-1"),
                             dict(self.android(11), draft=True), dict(self.android(12), prerelease=True)])
        api.assert_called_once_with("/latest")
        sync.urlopen.assert_not_called()
        data = json.loads((self.root / "versions.json").read_text("utf-8"))
        self.assertEqual(data["latest"], latest["tag_name"])
        self.assertEqual([r["tag_name"] for r in data["releases"]], ["android-v0.6.0-10", latest["tag_name"]])
        self.assertNotIn("untrusted", str(data))
        self.assertEqual(datetime.fromisoformat(data["syncedAt"]).tzinfo, timezone.utc)

    def test_pagination_includes_older_releases_and_rejects_partial_refresh(self):
        first = self.android(10)
        page = [first] + [item(f"site-{i}-1") for i in range(1, 100)]
        api = self.mock(sync, "release_api", side_effect=[page, [self.android(9)], first])
        sync.cache_releases(list(sync.releases()))
        self.assertEqual([call.args[0] for call in api.call_args_list],
                         ["?per_page=100&page=1", "?per_page=100&page=2", "/latest"])
        cache = self.root / "versions.json"
        previous = cache.read_bytes()
        self.assertEqual(len(json.loads(previous)["releases"]), 2)
        api.side_effect = [page, TimeoutError()]
        with self.assertRaises(TimeoutError):
            sync.cache_releases(list(sync.releases()))
        self.assertEqual(cache.read_bytes(), previous)

    def test_refresh_failure_keeps_cache_until_recovery(self):
        first, second = self.android(9), self.android(10)
        api = self.mock(sync, "release_api", return_value=first)
        sync.cache_releases([first])
        cache = self.root / "versions.json"
        previous = cache.read_bytes()
        limited = sync.HTTPError("url", 429, "limited", {}, io.BytesIO())
        self.addCleanup(limited.close)
        for error in (TimeoutError(), limited):
            api.side_effect = error
            with self.assertRaises(type(error)):
                sync.cache_releases([second])
            self.assertEqual(cache.read_bytes(), previous)
        api.side_effect = None
        api.return_value = second
        for entries in ([first], [second, dict(first, assets=[])], [dict(second, body="changed")]):
            with self.assertRaises(ValueError):
                sync.cache_releases(entries)
            self.assertEqual(cache.read_bytes(), previous)
        sync.cache_releases([second, first])
        self.assertEqual(json.loads(cache.read_bytes())["latest"], second["tag_name"])

    def test_invalid_latest_never_creates_cache(self):
        latest = self.android(9)
        apk = latest["assets"][0]
        api = self.mock(sync, "release_api")
        for change in (dict(draft=True), dict(prerelease=True), dict(assets=[apk, apk]),
                       dict(assets=[dict(apk, digest="bad")]), dict(assets=[dict(apk, size=0)]),
                       dict(published_at="invalid")):
            api.return_value = dict(latest, **change)
            with self.assertRaises(ValueError):
                sync.cache_releases([latest])
            self.assertFalse((self.root / "versions.json").exists())

    def test_untrusted_archive_rejected(self):
        data = io.BytesIO()
        with ZipFile(data, "w") as archive:
            archive.writestr("../bad.txt", "bad")
        with self.assertRaises(ValueError):
            sync.unpack_site(data, self.root / "public")
        self.assertFalse((self.root / "bad.txt").exists())

    def test_only_site_is_fetched_even_with_android_releases(self):
        self.assertEqual(sync.sync([self.android(10), self.site("site-2-1"), self.android(9)]), 0)
        self.assertEqual(sync.urlopen.call_count, 1)
        self.assertTrue(sync.urlopen.call_args.args[0].endswith("/site-2-1/website.zip"))
        for name in ("android", "downloads", "packages"):
            self.assertFalse((self.root / name).exists())

    def test_mismatched_hash_and_truncation_keep_previous_site(self):
        sync.sync_site([self.site("site-1-1")])
        previous = (self.root / "website/index.html").read_bytes()
        candidate = self.site("site-2-1")
        data = self.files["website.zip"]
        for bad in (data[:-1], bytes([255]) + data[1:], data + b"x"):
            self.files["website.zip"] = bad
            with self.assertRaises(ValueError):
                sync.sync_site([candidate])
            self.assertEqual((self.root / "website/index.html").read_bytes(), previous)
            self.assertFalse((self.root / "sites/site-2-1").exists())
