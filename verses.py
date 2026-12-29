"""Cut every quoted verse of the passage from the reciter now, before hours of recording."""
import json
from pathlib import Path

from bookpod.narrate import pieces
from bookpod.quran import load
from bookpod.reciter import open_reciter

config = json.loads(Path("config.json").read_text(encoding="utf-8"))["voxcpm"]
recite = open_reciter(config["reciter"], load(Path("data/quran-simple.txt")), Path("parts/quran"))
for n in (1, 2):
    book = Path("books-data/books/aysar-yasin/episodes") / f"ep00{n}.json"
    for kind, text, _ in pieces(json.loads(book.read_text(encoding="utf-8"))["paragraphs"]):
        if kind == "verse":
            print("VERSE", recite.cuts(text), f"{len(recite(text)) / 48000:.1f}", flush=True)
