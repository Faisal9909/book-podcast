"""Record a share of a sura's lessons: python narrate_lessons.py BOOK SHARE OF OUT [LESSON.PIECE ...]

Each piece is said again until its words, sounds and stops are right. With pieces named, only those."""
import json
import sys
from pathlib import Path

import soundfile

from bookpod import vox
from bookpod.listen import whisper
from bookpod.sounds import Ear
from bookpod.voice import RATE
from lessons import breath, lines, numbered
from trial import record, silences

book, share, of, out = Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]), Path(sys.argv[4])
todo = {f"{n}.{i}": text for n in range(1, len(list((book / "episodes").glob("ep*.json"))) + 1)
        for i, (text, _) in enumerate(lines(book, n))}
if sys.argv[5:]:  # said again: from other seeds than the first time, and others on each machine
    first = vox.seeds
    vox.seeds = lambda text: first(f"{share} {text}")
names = (sys.argv[5:] or sorted(todo, key=lambda name: -len(todo[name])))[share::of]
out.mkdir(parents=True)
if names:
    config = json.loads(Path("config.json").read_text(encoding="utf-8"))["voxcpm"]
    say, hear, ear = vox.voxcpm(config["model"], book.parent.parent / config["sample"]), whisper(), Ear()
for name in names:
    n, i = map(int, name.split("."))
    wave, right = record(todo[name], say, hear, ear, name)
    last = numbered(todo[name])
    if last is not None:
        wave = breath(wave, silences(wave), *ear.gap(wave, todo[name], last), RATE)
    soundfile.write(out / f"{n:02d}-{i:02d}-{'pass' if right else 'FAIL'}.wav", wave, RATE)
