"""The first request of a part, said again with a stop after each word being explained:
python trial.py N TAKE OUT

Paragraphs are said together and kept as they were said. Endings are left whole: the usual trim drops
whatever is under 3% of the peak, which can take the faint end of a last word.
"""
import itertools
import json
import sys
import time
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np
import soundfile
import torch

from bookpod.listen import compare, faults, stray, whisper
from bookpod.narrate import level, pieces, requests, shorter, spans
from bookpod.textnorm import words
from bookpod.voice import RATE
from bookpod.vox import SIZE, voxcpm

PAIRS = [(["ملك", "الملك", "ذو"], "ملك الملك ذو السلطان", "مالك المالك ذو السلطان"),
         (["مالك", "المالك", "صاحب"], "مالك المالك صاحب الملك", "ملك الملك صاحب الملك")]
TRIES, START = 2, time.time()
STOPS = [". ", "... ", "، "]  # what the narrator is given in place of the colon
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


def score(wave, options):
    import soxr
    from faster_whisper import WhisperModel
    from faster_whisper.tokenizer import Tokenizer

    if not hasattr(score, "m"):
        score.m = WhisperModel("large-v3-turbo", device="cpu", compute_type="int8")
    m = score.m
    tok = Tokenizer(m.hf_tokenizer, True, task="transcribe", language="ar")
    f = m.feature_extractor(soxr.resample(wave, RATE, 16000))
    frames = min(f.shape[-1], 3000)
    f = np.pad(f, ((0, 0), (0, max(0, 3000 - f.shape[-1]))))[:, :3000]
    enc = m.encode(f)
    return [float(np.mean(np.log(np.maximum(m.model.align(enc, tok.sot_sequence, [tok.encode(" " + o)],
            frames)[0].text_token_probs, 1e-9)))) for o in options]


def off(text, wave, heard):
    a, b, ops = compare(text, heard)
    count, shown, at = 0, [], {}
    for op, i1, i2, j1, j2 in ops:
        if i2 - i1 == j2 - j1:
            at.update({i1 + k: j1 + k for k in range(i2 - i1)})
        if op != "equal":
            want, got = "".join(a[i1:i2]), "".join(b[j1:j2])
            same = sum(x.size for x in SequenceMatcher(None, want, got, autojunk=False).get_matching_blocks())
            count += max(len(want), len(got)) - same
            shown.append(f"{' '.join(a[i1:i2])} > {' '.join(b[j1:j2])}")
    count += 50 * (bool(faults(text, heard)) + stray(wave, heard))
    for first, right, wrong in PAIRS:
        i = next((i for i in range(len(a)) if a[i : i + 3] == first), None)
        if i is None:
            continue
        if i not in at or i + 3 not in at:
            count += 20
            shown.append("pair not found")
            continue
        x, y = heard[at[i]].start, heard[at[i + 3]].end
        good, bad = score(wave[max(0, int((x - 0.15) * RATE)) : int((y + 0.1) * RATE)], [right, wrong])
        shown.append(f"PAIR {right.split()[0]} right={good:.2f} wrong={bad:.2f}")
        count += 100 * (good <= bad)
    return count, "; ".join(shown)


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


n, take, out = sys.argv[1], int(sys.argv[2]), Path(sys.argv[3])
config = json.loads(Path("config.json").read_text(encoding="utf-8"))["voxcpm"]
book = Path("books-data/books/aysar-fatiha/episodes")
plan = shorter(pieces(json.loads((book / f"ep00{n}.json").read_text(encoding="utf-8"))["paragraphs"]), SIZE)
span = [span for group in requests(plan, SIZE) for span in spans(group)][0]
runs = [plan[i][1] for i in span]
say, hear = voxcpm(config["model"], Path("books-data") / config["sample"]), whisper()
text = "\n\n".join(runs)
spoken = " ".join(r.replace(": ", STOPS[take % 3], 1) for r in runs)
turn = itertools.count(take * 1000 + 17)
seed = torch.manual_seed
torch.manual_seed = lambda _: seed(next(turn))  # every take gets readings of its own
out.mkdir()
for t in range(TRIES):
    wave, faint, broken = whole(say(spoken))
    heard = hear(wave)
    count, shown = off(text, wave, heard)
    count += 10 * broken
    good, seen = stops(runs, wave, heard)
    print(f"RESULT part {n} take {take} try {t + 1}: off={count} stops={good} [{seen}] {len(wave) / RATE:.1f}s "
          f"broken={broken} | {shown} | silences {[(round(x, 2), round(y - x, 2)) for x, y in silences(wave)]}", flush=True)
    soundfile.write(out / f"n{n}-{count + 1000 * (not good):05d}-{take}-{t}.wav", level(wave), RATE)
    if good and count <= 2:
        break
