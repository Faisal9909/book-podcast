"""How well does the vowel listener tell right from wrong on readings we already have?"""
import json, sys, time
from pathlib import Path
import numpy as np, soundfile
from bookpod.narrate import pieces, requests, shorter, spans
from bookpod.vowels import listener
n = sys.argv[1]
book = Path("books-data/books/aysar-fatiha/episodes")
plan = shorter(pieces(json.loads((book / f"ep00{n}.json").read_text(encoding="utf-8"))["paragraphs"]), 260)
runs = [plan[i][1] for i in [s for g in requests(plan, 260) for s in spans(g)][0]]
ear = listener()
for f in sorted(Path("takes").glob(f"n{n}-*.wav")):
    t = time.time()
    wave, _ = soundfile.read(f, dtype="float32")
    heard, base, found = ear.compare(wave, " ".join(runs))
    gains = np.array([g for *_, g in found])
    print(f"== {f.name} {len(wave)/24000:.1f}s fit={base:.2f} changes={len(gains)} likelier={np.sum(gains>0)} clear={np.sum(gains<-1)} took {time.time()-t:.0f}s")
    print("HEARD", heard)
    print("LIKELIER", [(w, c, round(g, 1)) for _, w, c, g in sorted(found, key=lambda x: -x[3]) if g > 0][:25])
    print("PAIR", [(k, w, c, round(g, 1)) for k, w, c, g in found if w[:1] == "م" and "ل" in w[:4] and len(w) < 8 and "long" in c][:8])
