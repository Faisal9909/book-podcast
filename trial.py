"""Record a passage paragraph by paragraph in the narrator of the book channels:
python trial.py N.PARAGRAPH OUT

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


def stop(text, wave, ear):
    """The silence after the words being explained, None when there are none to explain."""
    head, colon, rest = text.partition(": ")
    if not colon or not rest.strip():
        return None
    x, y = ear.gap(wave, text, len([w for w in head.split() if any(c.isalpha() for c in w)]) - 1)
    return max([b - a for a, b in silences(wave) if a >= x - 0.15 and b <= y + 0.2], default=0.0)


# how the text is put to the narrator, in turn; without its marks it was never read right
WAYS = [("marked", ". "), ("marked...", "... ")]


def parts(text, ends):
    """The text cut at the commas after words that keep getting a wrong ending: said last, a word is
    stopped on, as a reader pausing there would."""
    out = [[]]
    for word in text.split():
        out[-1].append(word)
        if word in ends and word[-1] in "،؛.":
            out.append([])
    return [" ".join(p) for p in out if p]


def stopped(part, sukun):
    """The part as a reader stopping on its last word says it: a full stop after it, and no short vowel at
    its end, since the narrator reads one there when it is written, and not always the one written."""
    word = part.rstrip("،؛.")
    bare = word.rstrip("\u064c\u064d\u064e\u064f\u0650")  # -an is kept, it is said as a long a
    return bare + ("\u0652" if sukun and bare != word and bare[-1] not in "ةىاوي\u0651" else "") + "."


def read(text, mark, ends, say, sukun):
    waves, faint, broken = [], 0.0, False
    cut_up = parts(text, ends)
    for k, part in enumerate(cut_up):
        if k < len(cut_up) - 1:
            part = stopped(part, sukun)
        wave, less, cut = whole(say(part.replace(": ", mark, 1)))
        waves += [level(wave), np.zeros(RATE // 8, np.float32)]
        faint, broken = max(faint, less), broken or cut
    return np.concatenate(waves[:-1]), faint, broken


def judge(text, wave, broken, hear, ear):
    """(what is wrong, how far it is from right)"""
    heard = hear(wave)
    a, b, _ = compare(text, heard)
    wrong = [f"words: {f}" for f in faults(text, heard)] + (["stray sound"] if stray(wave, heard) else [])
    want, got = "".join(a), "".join(b)
    lost = max(len(want), len(got)) - sum(m.size for m in SequenceMatcher(None, want, got, autojunk=False).get_matching_blocks())
    pause = stop(text, wave, ear)
    if pause is not None and pause < 0.2:
        wrong.append(f"no stop after the words explained: {pause:.2f}s")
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
    ends = [names[n] for n, what, gain in found if "|" in what and gain > CLEAR]
    return wrong, len(wrong) * 10 + len(bad) * 5 + lost, ends, f"stop {pause if pause is None else round(pause, 2)} | letters off {lost} | fit {fit:.3f} | {len(found)} sounds asked, nearest {near} | {sound}"


def paragraphs(n):
    book = Path("books-data/books/aysar-fatiha/episodes") / f"ep00{n}.json"
    return shorter(pieces(json.loads(book.read_text(encoding="utf-8"))["paragraphs"]), SIZE)


from bookpod.sounds import Ear

where, out = sys.argv[1], Path(sys.argv[2])
hear, ear = whisper(), Ear()
if where == "again":  # hear readings already kept: python trial.py again DIR
    failed = []
    for file in sorted(out.glob("*-pass.wav")):
        n, i = map(int, file.stem.split("-")[:2])
        wrong, _, _, seen = judge(paragraphs(n)[i][1], soundfile.read(file, dtype="float32")[0], False, hear, ear)
        failed += [file.stem] * bool(wrong)
        print(f"AGAIN {n}.{i} {wrong or 'PASS'} | {seen}", flush=True)
    print("AGAIN FAILED", failed)
    sys.exit()
n, i = map(int, where.split("."))
config = json.loads(Path("config.json").read_text(encoding="utf-8"))["voxcpm"]
say = voxcpm(config["model"], Path("books-data") / config["sample"])
out.mkdir()
text, best, ends = paragraphs(n)[i][1], None, set()
for t in range(TRIES):
    if best and time.time() - START > BUDGET:
        break
    way, mark = WAYS[t % len(WAYS)]
    wave, faint, broken = read(text, mark, ends, say, t % 2 == 1)
    wrong, far, bad, seen = judge(text, wave, broken, hear, ear)
    print(f"TRY {n}.{i} {t + 1} {way} {sorted(ends)}: {'PASS' if not wrong else wrong} {len(wave) / RATE:.1f}s | {seen}", flush=True)
    ends |= set(bad)
    if best is None or (bool(wrong), far) < best[0]:
        best = ((bool(wrong), far), level(wave), t + 1)
    if not wrong:
        break
print(f"KEPT {n}.{i} try {best[2]} {'PASS' if not best[0][0] else 'FAIL'} at {(time.time() - START) / 60:.0f} min", flush=True)
soundfile.write(out / f"{n}-{i:02d}-{'pass' if not best[0][0] else 'FAIL'}.wav", best[1], RATE)
