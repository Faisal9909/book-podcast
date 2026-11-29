"""Which episodes the workflow records: python -m bookpod.todo DATA SLUG all|1,2 HAVE.txt"""
import json
import sys
from pathlib import Path

from .store import Book


def missing(book: Book, wanted: str, have: list[str]) -> list[int]:
    known = sorted(int(f.stem[2:]) for f in (book.dir / "episodes").glob("ep*.json"))
    if wanted.strip() == "all":
        return [n for n in known if f"ep{n:02d}.mp3" not in have]
    chosen = [int(n) for n in wanted.split(",") if n.strip()]
    unknown = sorted(set(chosen) - set(known))
    if unknown:
        raise SystemExit(f"no such episode: {unknown}")
    return chosen


if __name__ == "__main__":
    data, slug, wanted, have = sys.argv[1:]
    print(json.dumps(missing(Book.open(Path(data), slug), wanted, Path(have).read_text().split())))
