"""Which episodes the workflow records, and what their files are called.

python -m bookpod.todo list DATA SLUG all|1,2 HAVE.txt
python -m bookpod.todo name DATA SLUG 1
"""
import json
import sys
from pathlib import Path

from .store import Book


# GitHub refuses a run with more than 256 jobs in its matrix; the next run takes the rest.
MOST_PER_RUN = 200


def missing(book: Book, wanted: str, have: list[str]) -> list[int]:
    known = book.episode_numbers()
    if wanted.strip() == "all":
        return [n for n in known if book.audio_name(n) not in have][:MOST_PER_RUN]
    try:
        chosen = [int(n) for n in wanted.split(",") if n.strip()]
    except ValueError:
        raise SystemExit("episodes are numbers separated by commas, or all") from None
    unknown = sorted(set(chosen) - set(known))
    if unknown:
        raise SystemExit(f"no such episode: {unknown}")
    return chosen


if __name__ == "__main__":
    command, data, slug, *rest = sys.argv[1:]
    book = Book.open(Path(data), slug)
    if command == "list":
        print(json.dumps(missing(book, rest[0], Path(rest[1]).read_text().split())))
    else:
        print(book.audio_name(int(rest[0])))
