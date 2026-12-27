"""Lay out a finished book's recordings for a channel published elsewhere.

python -m bookpod.carry DATA SLUG RELEASE OUT BASE_URL

Writes OUT/SLUG/*.mp3 and OUT/SLUG.json, the list the other channel reads. Stops if any episode
has no recording of its present text, so a channel is never replaced by part of a book.
"""
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

from .store import Book, read_json

MARKS = re.compile("[\u064b-\u0652\u0670]")


def seconds(mp3: Path) -> int:
    from mutagen.mp3 import MP3

    return round(MP3(mp3).info.length)


def carry(book: Book, release: Path, out: Path, base_url: str, length=seconds) -> list[dict]:
    names = {n: book.audio_name(n) for n in book.episode_numbers()}
    missing = [n for n, name in names.items() if not (release / name).exists()]
    if missing or not names:
        raise SystemExit(f"not recorded yet: {missing}")
    folder = out / book.slug
    folder.mkdir(parents=True, exist_ok=True)
    episodes = []
    for n, name in names.items():
        shutil.copyfile(release / name, folder / name)
        episode = read_json(book.episode_file(n), {})
        episodes.append({
            "id": "imp-" + hashlib.sha1(f"{book.slug}/{name}".encode()).hexdigest()[:16],
            "n": n,
            "title": episode["title"],
            "text": MARKS.sub("", "\n\n".join(episode["paragraphs"])),
            "url": f"{base_url}/{book.slug}/{name}",
            "bytes": (folder / name).stat().st_size,
            "duration": length(folder / name),
        })
    (out / f"{book.slug}.json").write_text(json.dumps(episodes, ensure_ascii=False, indent=1), encoding="utf-8")
    return episodes


if __name__ == "__main__":
    data, slug, release, out, base_url = sys.argv[1:]
    done = carry(Book.open(Path(data), slug), Path(release), Path(out), base_url)
    print(f"{len(done)} episodes, {sum(e['duration'] for e in done) / 3600:.1f} hours")
