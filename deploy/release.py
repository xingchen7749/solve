"""Build metadata used by GitHub Actions. No signing credentials required."""
from pathlib import Path
import re
import sys
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
ANDROID_TAG = re.compile(r"android-v(\d{1,6}\.\d{1,6}\.\d{1,6})-([1-9]\d{0,9})")
SITE_TAG = re.compile(r"site-([1-9]\d{0,17})-([1-9]\d{0,6})")
PAGES = {"index.html", "download/index.html", "changelog/index.html", "style.css", "main.js"}
MEDIA = {"media/" + item for item in ("home.png", "campus.png", "schedule-full.png",
                                      "list.png", "qr.png", "solve.svg")}


def build_site(destination):
    site = ROOT / "website"
    with ZipFile(destination, "w", ZIP_DEFLATED) as archive:
        for name in sorted(PAGES | MEDIA):
            path = site / name
            if not path.is_file() or path.is_symlink() or not path.stat().st_size:
                raise ValueError(f"Invalid website file: {name}")
            archive.write(path, name)


if __name__ == "__main__":
    if sys.argv[1:] != ["site"]:
        raise SystemExit("Usage: release.py site")
    build_site("website.zip")
