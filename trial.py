"""Record a passage paragraph by paragraph in the narrator of the book channels:
python trial.py N.PARAGRAPH OUT

A reading is kept only when its words, its sounds, the stops after the words being explained and its
ending are all right. A paragraph that never comes out right is reported and is not published.
"""
import json
import re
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
from spoken import meaning, verse
from trial_tools import STEP, closed, loudness, whole

TRIES, SAME, BUDGET, START = 10, 4, 70 * 60, time.time()
CLEAR = 0.0  # was 0.5; a wrong sound has to be this much likelier than the written one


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


def stopped_on(text, wave, ear, n):
    """Whether word number n ends on an m or n followed by silence, with no vowel between them."""
    words = [w for w in text.split() if any(c.isalpha() for c in w)]
    if [c for c in words[n] if c.isalpha()][-1] not in "من":
        return False
    if n == len(words) - 1:
        return closed(wave, len(wave) / RATE)
    x, y = ear.gap(wave, text, n)
    rests = [(b - a, a, b) for a, b in silences(wave) if a <= y + 0.1 and b >= x - 0.1]
    if not rests:
        return False
    _, a, b = max(rests)
    return closed(wave, min(b - 0.02, a + 0.2))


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
    wronged = {n for n, what, gain in found if "|" in what and gain > CLEAR}
    fine = {n for n in wronged if stopped_on(text, wave, ear, n)}  # the vowel heard there was never said
    found = [f for f in found if not ("|" in f[1] and f[0] in fine)]
    bad = [f"{names[n]} {what} {gain:.1f}" for n, what, gain in found if gain > CLEAR]
    if bad:
        wrong.append(f"sounds: {bad}")
    if fit < -0.12:
        wrong.append(f"far from the text: {fit:.2f}")
    near = sorted((round(gain, 1), names[n], what) for n, what, gain in found)[-2:]
    ends = [names[n] for n, what, gain in found if "|" in what and gain > CLEAR]
    return wrong, len(wrong) * 10 + len(bad) * 5 + lost, ends, f"stopped on {[names[n] for n in fine]} | stop {pause if pause is None else round(pause, 2)} | letters off {lost} | fit {fit:.3f} | {len(found)} sounds asked, nearest {near} | {sound}"


def paragraphs(n):
    if n in (3, 4):
        return [("prose", t, "sentence") for t in (meaning() if n == 3 else verse())]
    book = Path("books-data/books/aysar-yasin/episodes") / f"ep00{n}.json"
    return shorter(pieces(json.loads(book.read_text(encoding="utf-8"))["paragraphs"]), SIZE)


def record(text, say, hear, ear, name):
    """(the best reading, whether it is right), told as it goes under the name."""
    best, ends, begun, always = None, set(), time.time(), None
    for t in range(TRIES):
        if best and time.time() - begun > BUDGET:
            break
        way, mark = WAYS[t % len(WAYS)]
        wave, faint, broken = read(text, mark, ends, say, t % 2 == 1)
        wrong, far, bad, seen = judge(text, wave, broken, hear, ear)
        print(f"TRY {name} {t + 1} {way} {sorted(ends)}: {'PASS' if not wrong else wrong} {len(wave) / RATE:.1f}s | {seen}", flush=True)
        ends |= set(bad)
        if best is None or (bool(wrong), far) < best[0]:
            best = ((bool(wrong), far), level(wave), t + 1)
        if not wrong:
            break
        missed = {m for w in wrong if w.startswith("sounds") for m in re.findall(r"['\"](\S+ \S+) [\d.]+['\"]", w)}
        always = missed if always is None else always & missed
        if t + 1 >= SAME and always:  # said wrong every time: the sentence is to be changed, not said again
            print(f"ALWAYS {name} {sorted(always)}", flush=True)
            break
    print(f"KEPT {name} try {best[2]} {'PASS' if not best[0][0] else 'FAIL'} at {(time.time() - START) / 60:.0f} min", flush=True)
    return best[1], not best[0][0]


def main():
    from bookpod.sounds import Ear

    where, out = sys.argv[1], Path(sys.argv[2])
    hear, ear = whisper(), Ear()
    if where == "again":  # hear readings already made, and name them by what is heard: python trial.py again DIR
        failed = []
        for file in sorted(out.glob("*.wav")):
            n, i = map(int, file.stem.split("-")[:2])
            wrong, _, _, seen = judge(paragraphs(n)[i][1], soundfile.read(file, dtype="float32")[0], False, hear, ear)
            failed += [file.stem] * bool(wrong)
            file.rename(out / f"{n}-{i:02d}-{'FAIL' if wrong else 'pass'}.wav")
            print(f"AGAIN {n}.{i} {wrong or 'PASS'} | {seen}", flush=True)
        print("AGAIN FAILED", failed)
        sys.exit()
    n, i = map(int, where.split("."))
    config = json.loads(Path("config.json").read_text(encoding="utf-8"))["voxcpm"]
    say = voxcpm(config["model"], Path("books-data") / config["sample"])
    out.mkdir()
    kept, right = record(paragraphs(n)[i][1], say, hear, ear, where)
    if n == 4:  # leave out the word that led into the verse, at the quietest moment before the next
        from bookpod.reciter import faded, quietest

        x, y = ear.gap(kept, paragraphs(n)[i][1], 0)
        cut = quietest(kept, (x + y) / 2, max(0.06, (y - x) / 2))
        print(f"CUT gap {x:.2f}-{y:.2f} at {cut / RATE:.2f} of {len(kept) / RATE:.2f}s", flush=True)
        kept = faded(kept[cut:])
    soundfile.write(out / f"{n}-{i:02d}-{'pass' if right else 'FAIL'}.wav", kept, RATE)


if __name__ == "__main__":
    main()
