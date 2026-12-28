"""Record a passage paragraph by paragraph in the narrator of the book channels:
python trial.py N SLOT SLOTS OUT

A reading is kept only when its words, its sounds, the stops after the words being explained and its
ending are all right. A paragraph that never comes out right is reported and is not published.
"""
import json
import sys
import time
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np
import soundfile

from bookpod.listen import compare, faults, stray, whisper
from bookpod.narrate import level, pieces, shorter
from bookpod.textnorm import strip_diacritics, words
from bookpod.voice import RATE
from bookpod.vox import SIZE, voxcpm

TRIES, BUDGET, START = 10, 70 * 60, time.time()
CLEAR = 0.5  # a wrong sound has to be this much likelier than the written one
STEP = RATE // 50


def loudness(wave):
    n = len(wave) // STEP
    return np.sqrt(np.square(wave[: n * STEP]).reshape(n, STEP).mean(1))


def whole(wave):
    """Trim the silence only, and say how much the usual trim would have cut from the end."""
    loud = loudness(wave)
    floor = max(np.percentile(loud, 5) * 2, loud.max() * 0.004)
    on = np.where(loud > floor)[0]
    start, end = max(0, on[0] * STEP - RATE // 20), min(len(wave), (on[-1] + 1) * STEP + RATE // 8)
    usual = np.where(np.abs(wave) > max(np.abs(wave).max() * 0.03, 1e-4))[0][-1] + int(RATE * 0.03)
    faint = max(0, (on[-1] + 1) * STEP - usual) / RATE
    broken = loud[-2:].max() > loud.max() * 0.05  # the sound stops while a word is still being said
    out = wave[start:end].copy()
    fade = min(len(out), RATE // 25)
    out[-fade:] *= np.linspace(1, 0, fade, dtype=np.float32)
    return out, faint, broken


def silences(wave):
    quiet = np.append(loudness(wave) < loudness(wave).max() * 0.03, False)
    out, start = [], None
    for k, q in enumerate(quiet):
        if q and start is None:
            start = k
        elif not q and start is not None:
            if k - start >= 11:  # 0.22 s
                out.append((start * 0.02, k * 0.02))
            start = None
    return out


def stops(runs, wave, heard):
    """Whether every word being explained is followed by a silence, with sound on both sides of it."""
    a, _, ops = compare(" ".join(runs), heard)
    at = {i1 + k: j1 + k for _, i1, i2, j1, j2 in ops if i2 - i1 == j2 - j1 for k in range(i2 - i1)}
    seen, good, before = [], True, 0
    for run in runs:
        head, colon, rest = run.partition(": ")
        if colon and rest:
            i = before + len(words(head)) - 1
            j = at.get(i)
            if j is None or j + 1 >= len(heard):
                seen.append(f"{a[i]}: not found")
                good = False
            else:
                x, y = heard[j].start, heard[j + 1].end
                gaps = [g for g in silences(wave) if g[0] - x >= 0.2 and y - g[1] >= 0.15]
                seen.append(f"{a[i]}: {gaps[0][1] - gaps[0][0]:.2f}s" if gaps else f"{a[i]}: JOINED")
                good = good and bool(gaps)
        before += len(words(run))
    return good, "; ".join(seen)



def bare(text):
    return strip_diacritics(text)


# how the text is put to the narrator, in turn: it does not always heed the marks
WAYS = [("marked", lambda t: t.replace(": ", ". ", 1)), ("bare", lambda t: bare(t).replace(": ", ". ", 1)),
        ("marked...", lambda t: t.replace(": ", "... ", 1))]


def judge(text, wave, broken, hear, ear):
    """(what is wrong, how far it is from right)"""
    heard = hear(wave)
    a, b, _ = compare(text, heard)
    wrong = [f"words: {f}" for f in faults(text, heard)] + (["stray sound"] if stray(wave, heard) else [])
    want, got = "".join(a), "".join(b)
    lost = max(len(want), len(got)) - sum(m.size for m in SequenceMatcher(None, want, got, autojunk=False).get_matching_blocks())
    good, seen = stops([text], wave, heard)
    if not good:
        wrong.append(f"no stop: {seen}")
    long = [round(y - x, 2) for x, y in silences(wave) if y - x > 1.2]
    if long:
        wrong.append(f"long silence {long}")
    if broken:
        wrong.append("the end is cut")
    sound, fit, found = ear.compare(wave, text)
    names = [w for w in text.split() if any(c.isalpha() for c in w)]
    bad = [f"{names[n]} {what} {gain:.1f}" for n, what, gain in found if gain > CLEAR]
    if bad:
        wrong.append(f"sounds: {bad}")
    if fit < -0.12:
        wrong.append(f"far from the text: {fit:.2f}")
    near = sorted((round(gain, 1), names[n], what) for n, what, gain in found)[-2:]
    return wrong, len(wrong) * 10 + len(bad) * 5 + lost, f"letters off {lost} | fit {fit:.3f} | {len(found)} sounds asked, nearest {near} | {sound}"


n, slot, slots, out = int(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]), Path(sys.argv[4])
config = json.loads(Path("config.json").read_text(encoding="utf-8"))["voxcpm"]
book = Path("books-data/books/aysar-fatiha/episodes")
plan = shorter(pieces(json.loads((book / f"ep00{n}.json").read_text(encoding="utf-8"))["paragraphs"]), SIZE)
mine = [i for i, (kind, *_) in enumerate(plan) if kind == "prose"][slot::slots]
out.mkdir()
if mine:
    from bookpod.sounds import Ear

    say, hear, ear = voxcpm(config["model"], Path("books-data") / config["sample"]), whisper(), Ear()
for i in mine:
    text, best = plan[i][1], None
    for t in range(TRIES):
        if best and time.time() - START > BUDGET:
            break
        way, put = WAYS[t % len(WAYS)]
        wave, faint, broken = whole(say(put(text)))
        wrong, far, seen = judge(text, wave, broken, hear, ear)
        print(f"TRY {n}.{i} {t + 1} {way}: {'PASS' if not wrong else wrong} {len(wave) / RATE:.1f}s | {seen}", flush=True)
        if best is None or (bool(wrong), far) < best[0]:
            best = ((bool(wrong), far), level(wave), t + 1)
        if not wrong:
            break
    print(f"KEPT {n}.{i} try {best[2]} {'PASS' if not best[0][0] else 'FAIL'} at {(time.time() - START) / 60:.0f} min", flush=True)
    soundfile.write(out / f"{n}-{i:02d}-{'pass' if not best[0][0] else 'FAIL'}.wav", best[1], RATE)
