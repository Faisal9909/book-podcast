"""Put the best new reading in place of the first request of parts 1 and 2: python join.py"""
from pathlib import Path

import numpy as np
import soundfile

for n in (1, 2):
    best = sorted(Path("takes").glob(f"n{n}-*.wav"))[0]
    print("part", n, "uses", best.name)
    if int(best.name.split("-")[1]) > 2:
        raise SystemExit("no reading passed")
    new, rate = soundfile.read(best, dtype="float32")
    old, rate2 = soundfile.read(f"part{n}.wav", dtype="float32")
    assert rate == rate2
    edges = np.flatnonzero(np.diff(np.concatenate([[1], old != 0, [1]]).astype(int)))
    long = [(a, b) for a, b in zip(edges[::2], edges[1::2]) if b - a >= rate * 0.79]
    (_, start), (end, _) = long[:2]  # the pauses put after the verse and after the request
    print("replaces", round(start / rate, 2), "to", round(end / rate, 2), "with", round(len(new) / rate, 2), "s")
    soundfile.write(f"part{n}.wav", np.concatenate([old[:start], new, old[end:]]), rate)
