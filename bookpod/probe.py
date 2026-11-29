"""Every episode must answer what podcast apps ask: a HEAD, and part of the file.

python -m bookpod.probe SITE_DIR SITE_URL
"""
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path


def _status(url: str, **kw) -> int:
    try:
        with urllib.request.urlopen(urllib.request.Request(url, **kw), timeout=60) as res:
            return res.status
    except urllib.error.HTTPError as exc:
        return exc.code
    except OSError:
        return 0


def _good(url: str) -> bool:
    return _status(url, method="HEAD") == 200 and _status(url, headers={"Range": "bytes=0-99"}) == 206


def broken(urls: list[str], tries: int = 5, wait: float = 20) -> list[int]:
    """Positions of the addresses that still fail; a fresh site takes a moment to answer."""
    left = list(range(len(urls)))
    for attempt in range(tries):
        left = [i for i in left if not _good(urls[i])]
        if not left:
            break
        if attempt < tries - 1:
            time.sleep(wait)
    return left


if __name__ == "__main__":
    site, base = Path(sys.argv[1]), sys.argv[2].rstrip("/")
    files = sorted(site.rglob("*.mp3"))
    bad = broken([f"{base}/{f.relative_to(site).as_posix()}" for f in files])
    print(f"{len(files) - len(bad)} of {len(files)} addresses answer")
    sys.exit(bool(bad))
