"""Publish validated website snapshots and Android metadata to a shared Linux volume."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import time
from tempfile import TemporaryDirectory
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from zipfile import ZipFile

from release import ANDROID_TAG, SITE_TAG, PAGES, MEDIA

REPO = os.environ.get("SOLVE_REPO", "xingchen7749/solve")
ROOT = Path(os.environ.get("SOLVE_ROOT", "/srv/solve"))
SITE_LIMIT = 16 * 1024**2
SYNC_INTERVAL = 15 * 60
RETRY_INTERVAL = 60


def require(condition, message):
    if not condition:
        raise ValueError(message)


def open_remote(request, timeout):
    for attempt in range(4):
        try:
            return urlopen(request, timeout=timeout)
        except (URLError, TimeoutError, ConnectionError) as error:
            if attempt == 3 or (isinstance(error, HTTPError) and error.code < 500):
                raise
            time.sleep(2 ** attempt)


def release_api(path):
    require(re.fullmatch(r"[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+", REPO), "Invalid repository")
    request = Request(f"https://api.github.com/repos/{REPO}/releases{path}",
                      headers={"User-Agent": "Solve-Release-Sync", "Accept": "application/vnd.github+json"})
    with open_remote(request, timeout=30) as response:
        limit = 8 * 1024**2
        data = response.read(limit + 1)
        require(len(data) <= limit, "Release response too large")
        return json.loads(data)


def releases():
    page = 1
    while True:
        items = release_api(f"?per_page=100&page={page}")
        require(isinstance(items, list), "Invalid release list")
        for item in items:
            if not item["draft"]:
                yield item
        if len(items) < 100:
            return
        page += 1


def digest(path):
    with path.open("rb") as data:
        return hashlib.file_digest(data, "sha256").hexdigest()


def asset_info(item, name, limit):
    assets = [a for a in item["assets"] if a["name"] == name and a["state"] == "uploaded"]
    require(len(assets) == 1, "Missing release asset")
    size, sha = assets[0]["size"], assets[0].get("digest") or ""
    require(type(size) is int and 0 < size <= limit and re.fullmatch("sha256:[a-f0-9]{64}", sha),
            "Invalid release asset")
    return size, sha[7:]


def android_metadata(item):
    tag = item["tag_name"]
    match = ANDROID_TAG.fullmatch(tag)
    require(match and tag.isascii() and int(match[2]) <= 2_100_000_000
            and item["draft"] is False and item["prerelease"] is False, "Invalid Android release")
    name = f"Solve-{match[1]}-{match[2]}.apk"
    size, sha = asset_info(item, name, 128 * 1024**2)
    published = datetime.fromisoformat(item["published_at"])
    require(published.tzinfo is not None, "Missing publication timezone")
    return dict(tag_name=tag, draft=False, prerelease=False, published_at=published.isoformat(),
                body=(item.get("body") or "").strip()[:1500],
                assets=[dict(name=name, size=size, digest="sha256:" + sha, state="uploaded")])


def cache_releases(items):
    # GitHub can designate an older build as latest. Never mix two publication states.
    latest = android_metadata(release_api("/latest"))
    versions = {}
    for item in items:
        tag = item["tag_name"]
        if ANDROID_TAG.fullmatch(tag) and not item["draft"] and not item["prerelease"]:
            versions[tag] = android_metadata(item)
    tag = latest["tag_name"]
    require(versions.get(tag) == latest, "Inconsistent latest release")
    snapshot = dict(syncedAt=datetime.now(timezone.utc).isoformat(), latest=tag,
                    releases=list(versions.values()))
    staged = ROOT / "versions.next"
    staged.write_text(json.dumps(snapshot, ensure_ascii=False), encoding="utf-8")
    staged.replace(ROOT / "versions.json")


def fetch(item, name, dest, limit, seed=None):
    size, expected = asset_info(item, name, limit)
    url = f"https://github.com/{REPO}/releases/download/{item['tag_name']}/{name}"
    stream = (seed / name).open("rb") if seed else open_remote(url, timeout=90)
    with stream as response, dest.open("xb") as output:
        if not seed:
            require(response.geturl().startswith("https://"), "Expected HTTPS")
        remaining = size
        while remaining:
            block = response.read(min(1024**2, remaining))
            require(block, "Truncated asset")
            output.write(block)
            remaining -= len(block)
        require(not response.read(1), "Excess asset data")
    require(digest(dest) == expected, "Digest mismatch")


def switch(channel, target):
    # Replace a symlink in the same filesystem, never edit live files.
    link = ROOT / (channel + ".next")
    link.unlink(missing_ok=True)
    link.symlink_to(target.relative_to(ROOT), target_is_directory=True)
    link.replace(ROOT / channel)


def unpack_site(archive, target):
    with ZipFile(archive) as bundle:
        names = bundle.namelist()
        require(set(names) == PAGES | MEDIA and len(names) == len(set(names)), "Invalid website archive")
        require(sum(i.file_size for i in bundle.infolist()) <= SITE_LIMIT, "Website too large")
        for name in names:
            data = bundle.read(name)
            require(data, "Empty website file")
            if name.endswith(".html"):
                require(b"/main.js" in data and b"/style.css" in data, "Incomplete HTML")
            path = target / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)


def site_key(tag):
    return tuple(map(int, SITE_TAG.fullmatch(tag).groups()))


def sync_site(items, seed=None):
    versions = {r["tag_name"]: r for r in items if SITE_TAG.fullmatch(r["tag_name"]) and r["prerelease"]}
    if not versions or (ROOT / "website.paused").exists():
        return
    tag = max(versions, key=site_key)
    current = (ROOT / "website").resolve().name
    if SITE_TAG.fullmatch(current) and site_key(tag) <= site_key(current):
        return
    target = ROOT / "sites" / tag
    if not target.exists():
        target.parent.mkdir(exist_ok=True)
        with TemporaryDirectory(dir=ROOT) as temp:
            archive = Path(temp) / "website.zip"
            fetch(versions[tag], "website.zip", archive, SITE_LIMIT, seed)
            staged = Path(temp) / "public"
            unpack_site(archive, staged)
            staged.rename(target)
    switch("website", target)
    print("Published", tag)


def rollback(tag):
    require(SITE_TAG.fullmatch(tag), "Invalid site tag")
    target = ROOT / "sites" / tag
    require((target / "index.html").is_file(), "Unknown local version")
    (ROOT / "website.paused").touch()
    switch("website", target)
    print("Website pinned to", tag)


def sync(items, seed=None):
    try:
        sync_site(items, seed)
        return 0
    except Exception as error:
        # Network exceptions may include a signed redirect URL.
        print("Website sync failed:", type(error).__name__, file=sys.stderr)
        return 1


def run_once(args):
    import fcntl

    ROOT.mkdir(parents=True, exist_ok=True)
    with (ROOT / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if len(args) == 2 and args[0] == "rollback":
            rollback(args[1])
            return 0
        if args == ["seed"]:
            # Only the offline installer mounts this directory.
            seed = Path("/seed")
            result = sync(json.loads((seed / "releases.json").read_text("utf-8")), seed)
            require((ROOT / "website/index.html").is_file(),
                    "Missing initial release")
            return result
        if args == ["resume"]:
            (ROOT / "website.paused").unlink(missing_ok=True)
        elif args:
            raise SystemExit("Usage: sync_release.py [watch|health|seed|rollback site-N-M|resume]")
        items = list(releases())
        try:
            cache_releases(items)
        except Exception as error:
            print("Version sync failed:", type(error).__name__, file=sys.stderr)
            result = 1
        else:
            result = 0
        result |= sync(items)
        if result == 0:
            (ROOT / ".last-success").touch()
            print("Checked GitHub releases", datetime.now(timezone.utc).isoformat())
        return result


def checked_sync(args):
    try:
        return run_once(args)
    except Exception as error:
        # Avoid leaking signed download URLs in container logs.
        print("Sync failed:", type(error).__name__, file=sys.stderr)
        return 1


def main(args):
    if args == ["health"]:
        marker = ROOT / ".last-success"
        return int(not marker.exists() or time.time() - marker.stat().st_mtime > 3 * SYNC_INTERVAL)
    if args == ["watch"]:
        while True:
            # Release the file lock before sleeping so operators can sync or roll back immediately.
            result = checked_sync([])
            time.sleep(RETRY_INTERVAL if result else SYNC_INTERVAL)
    return checked_sync(args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
