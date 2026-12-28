"""How well does the vowel listener tell right from wrong? python probe.py takes|part|quran N"""
import json, sys, time
from collections import Counter, defaultdict
from pathlib import Path
import numpy as np, soundfile
from bookpod.narrate import pieces, requests, shorter, spans
from bookpod.sounds import Ear
kind, n = sys.argv[1:]
jobs = []
if kind == "quran":
    import io, subprocess, urllib.request
    lines = dict((tuple(l.split("|")[:2]), l.split("|")[2].strip()) for l in open("data/quran-simple.txt", encoding="utf-8") if l.count("|") == 2)
    for sura, verse in [(1, v) for v in range(2, 8)] + [(59, 22), (59, 23), (59, 24), (114, 2), (62, 1), (3, 26)]:
        raw = urllib.request.urlopen(f"https://everyayah.com/data/Saood_ash-Shuraym_128kbps/{sura:03d}{verse:03d}.mp3").read()
        pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", "-", "-f", "f32le", "-ac", "1", "-ar", "24000", "-"], input=raw, capture_output=True, check=True).stdout
        jobs.append((f"{sura}:{verse}", np.frombuffer(pcm, np.float32), lines[str(sura), str(verse)]))
else:
    book = Path("books-data/books/aysar-fatiha/episodes")
    plan = shorter(pieces(json.loads((book / f"ep00{n}.json").read_text(encoding="utf-8"))["paragraphs"]), 260)
    groups = [s for g in requests(plan, 260) for s in spans(g)]
    if kind == "takes":
        for f in sorted(Path("takes").glob(f"n{n}-*.wav")):
            jobs.append((f.name, soundfile.read(f, dtype="float32")[0], " ".join(plan[i][1] for i in groups[0])))
    else:  # the published part: pieces lie between the exact zeros of the pauses put in
        wave, rate = soundfile.read(f"part{n}.wav", dtype="float32")
        edges = np.flatnonzero(np.diff(np.concatenate([[1], wave != 0, [1]]).astype(int)))
        cuts = [(a, b) for a, b in zip(edges[::2], edges[1::2]) if b - a >= rate * 0.1] 
        starts = [0] + [b for a, b in cuts]; ends = [a for a, b in cuts] + [len(wave)]
        waves = [wave[a:b] for a, b in zip(starts, ends) if b - a > rate * 0.2]
        owners = sorted([g[0] for g in groups] + [i for i, p in enumerate(plan) if p[0] == "verse"])
        print("waves", len(waves), "owners", len(owners))
        for w, o in zip(waves, owners):
            g = next((g for g in groups if g[0] == o), [o])
            jobs.append((f"part{n}#{o}{plan[o][0]}", w, " ".join(plan[i][1] for i in g)))
ear = Ear()
lost, asked, items = Counter(), Counter(), defaultdict(list)
for name, wave, text in jobs:
    t = time.time()
    heard, base, found = ear.compare(wave, text)
    all_words = [w for w in text.split() if any(c.isalpha() for c in w)]
    for k, c, g in found:
        a, b = c.split(">")
        key = "stopped" if "." in a else "length" if a[0] == b[0] and a in ("a", "i", "u", "aa", "ii", "uu") else "vowel" if a in ("a", "i", "u", "aa", "ii", "uu") else "doubling"
        asked[key] += 1; lost[key] += g > 0
        items[k, all_words[k], c].append(round(g, 1))
    print(f"== {name} {len(wave)/24000:.1f}s fit={base:.3f} took {time.time()-t:.0f}s")
    print("HEARD", heard)
    print("LOST", [(k, all_words[k], c, round(g, 1)) for k, c, g in sorted(found, key=lambda x: -x[2]) if g > 0])
print("TALLY", {k: f"{lost[k]}/{asked[k]}" for k in asked})
if kind == "takes":
    for (k, w, c), g in sorted(items.items(), key=lambda x: -np.median(x[1])):
        if sum(x > 0 for x in g) >= 2: print("ITEM", k, w, c, g)
