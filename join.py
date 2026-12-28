"""Put the paragraphs and the reciter's verses together: python join.py OUT.wav"""
import json
import sys
from pathlib import Path

import numpy as np
import soundfile

from bookpod.narrate import PAUSE, level, pieces, shorter
from bookpod.quran import load
from bookpod.reciter import open_reciter
from bookpod.synth import trim
from bookpod.voice import RATE
from bookpod.vox import SIZE

config = json.loads(Path("config.json").read_text(encoding="utf-8"))["voxcpm"]
recite = open_reciter(config["reciter"], load(Path("data/quran-simple.txt")), Path("parts/quran"))
out, failed = [], []
for n in (1, 2, 3):
    book = Path("books-data/books/aysar-fatiha/episodes") / f"ep00{n}.json"
    for i, (kind, text, pause) in enumerate(shorter(pieces(json.loads(book.read_text(encoding="utf-8"))["paragraphs"]), SIZE)):
        if kind == "verse":
            wave = level(trim(recite(text), 0.15))
        else:
            file = next(Path("takes").glob(f"{n}-{i:02d}-*.wav"))
            failed += [file.name] * ("FAIL" in file.name)
            wave = soundfile.read(file, dtype="float32")[0]
        print(f"AT {sum(map(len, out)) / RATE:.1f}s piece {n}.{i} {kind} {len(wave) / RATE:.1f}s")
        out += [wave, np.zeros(int(RATE * PAUSE[pause]), np.float32)]
    out.append(np.zeros(RATE, np.float32))
soundfile.write(sys.argv[1], np.concatenate(out[:-2]), RATE)
print("FAILED", failed)
