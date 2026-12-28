"""One part of the sample in the narrator of the book channels: python trial.py N OUT.wav

Paragraphs are said together and kept as they were said. Endings are left whole: the usual trim drops
whatever is under 3% of the peak, which can take the faint end of a last word.
"""
import json
import sys
import time
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np
import soundfile

from bookpod.listen import compare, faults, stray, whisper
from bookpod.narrate import PAUSE, level, pieces, requests, shorter, spans
from bookpod.quran import load
from bookpod.reciter import open_reciter
from bookpod.synth import trim
from bookpod.voice import RATE
from bookpod.vox import SIZE, voxcpm

PAIRS = [(["ملك", "الملك", "ذو"], "ملك الملك ذو السلطان", "مالك المالك ذو السلطان"),
         (["مالك", "المالك", "صاحب"], "مالك المالك صاحب الملك", "ملك الملك صاحب الملك")]
TRIES, BUDGET, START = 5, 200 * 60, time.time()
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


def said(text, say, hear):
    best = None
    for n in range(TRIES):
        if best and time.time() - START > BUDGET:
            break
        wave, faint, broken = whole(say(text))
        count, shown = off(text, wave, hear(wave))
        count += 10 * broken
        print(f"  try {n + 1}: off={count} {len(wave) / RATE:.1f}s usual trim cuts {faint:.2f}s broken={broken} | {shown}", flush=True)
        if best is None or count < best[0]:
            best = (count, wave)
        if count <= 2:
            break
    print(f"  kept off={best[0]} at {(time.time() - START) / 60:.0f} min", flush=True)
    return level(best[1])


n, out = sys.argv[1:]
config = json.loads(Path("config.json").read_text(encoding="utf-8"))["voxcpm"]
book = Path("books-data/books/aysar-fatiha/episodes")
plan = shorter(pieces(json.loads((book / f"ep00{n}.json").read_text(encoding="utf-8"))["paragraphs"]), SIZE)
say, hear = voxcpm(config["model"], Path("books-data") / config["sample"]), whisper()
recite = open_reciter(config["reciter"], load(Path("data/quran-simple.txt")), Path("parts/quran"))
together = [span for group in requests(plan, SIZE) for span in spans(group)]
waves = {}
for i, (kind, text, pause) in enumerate(plan):
    if kind == "verse":
        waves[i] = (level(trim(recite(text), 0.15)), pause)
for span in together:
    print(f"request of {len(span)} pieces", flush=True)
    waves[span[0]] = (said("\n\n".join(plan[i][1] for i in span), say, hear), plan[span[-1]][2])
soundfile.write(out, np.concatenate([x for i in sorted(waves) for x in (waves[i][0], np.zeros(int(RATE * PAUSE[waves[i][1]]), np.float32))]), RATE)
