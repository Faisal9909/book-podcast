"""Put the sample together: python join2.py FULL.mp3 TAKES OUT.wav [SPOKEN]

The opening verses come out of one unbroken recitation of the sura, so nothing is cut between them.
With SPOKEN (a folder of readings) the verses quoted in the explanation are the narrator's.
"""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import soundfile

from bookpod.narrate import PAUSE, level, pieces, shorter
from bookpod.quran import load
from bookpod.reciter import faded, open_reciter
from bookpod.synth import trim
from bookpod.voice import RATE
from bookpod.vox import SIZE

full, takes, out_file = sys.argv[1], Path(sys.argv[2]), sys.argv[3]
spoken = Path(sys.argv[4]) if len(sys.argv) > 4 else None
sura = np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-i", full, "-t", "40", "-f", "f32le", "-ac", "1", "-ar", str(RATE), "-"],
                                    check=True, capture_output=True).stdout, np.float32)
EDGE = {1: 3.135, 2: 5.434, 5: 12.8, 8: 28.291}  # where each verse begins in it, matched against the files by verse
config = json.loads(Path("config.json").read_text(encoding="utf-8"))["voxcpm"]
recite = open_reciter(config["reciter"], load(Path("data/quran-simple.txt")), Path("parts/quran"))


def verse(text):
    cuts = recite.cuts(text)
    if len(cuts) > 1:  # several verses: the unbroken recording, from the first to the last
        a, b = cuts[0], cuts[-1]
        assert a[0] == b[0] == 36 and a[2] is None and b[3] is None
        return faded(sura[int(EDGE[a[1]] * RATE) : int(EDGE[b[1] + 1] * RATE)], 0.03, 0.12)
    return trim(recite(text), 0.15)


def plan(n):
    book = Path("books-data/books/aysar-yasin/episodes") / f"ep00{n}.json"
    return shorter(pieces(json.loads(book.read_text(encoding="utf-8"))["paragraphs"]), SIZE)


out = []


def add(wave, pause, name):
    print(f"AT {sum(map(len, out)) / RATE:.1f}s {name} {len(wave) / RATE:.1f}s")
    out.extend([wave, np.zeros(int(RATE * pause), np.float32)])


def take(folder, name):
    return soundfile.read(next(folder.glob(f"{name}-*.wav")), dtype="float32")[0]


for n in (1, 2):
    for i, (kind, text, pause) in enumerate(plan(n)):
        name = f"{n}-{i:02d}"
        if spoken and (n, i) != (1, 0):
            if n == 2 and 1 <= i <= 16:
                if i == 1:
                    files = sorted(spoken.glob("3-*.wav"))
                    for k, f in enumerate(files):
                        # the paragraph turns before «وقوله تعالى لقد حق», and the last flows into what follows
                        add(soundfile.read(f, dtype="float32")[0], PAUSE["paragraph"] if k == len(files) - 3 else PAUSE["sentence"], f.stem)
                continue
            if kind == "verse":
                add(take(spoken, "4-01"), PAUSE[pause], "4-01")
                continue
        add(level(verse(text)) if kind == "verse" else take(takes, name), PAUSE[pause], name)
    add(np.zeros(1, np.float32), 1.0 - PAUSE["paragraph"], "between")
soundfile.write(out_file, np.concatenate(out[:-3]), RATE)
