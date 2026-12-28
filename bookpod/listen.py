"""Hear a recording back and compare it with the text: a voice must add nothing and leave nothing out."""
from dataclasses import dataclass
from difflib import SequenceMatcher

import numpy as np

from .compare import unify
from .textnorm import words
from .voice import RATE

EXTRA = 9  # letters said beyond the text, or left out of it, that cannot be the listener's own slip
ALIKE = 0.5
AGREE = 0.85  # of all letters
HOLE = 4.0  # seconds without a known word


@dataclass
class Word:
    text: str
    start: float
    end: float


def _join(items: list[str]) -> str:
    return "".join(items)


def compare(text: str, heard: list[Word]):
    a = [unify(w) for w in words(text)]
    b = [unify("".join(words(w.text))) for w in heard]
    return a, b, SequenceMatcher(None, a, b, autojunk=False).get_opcodes()


def faults(text: str, heard: list[Word]) -> list[str]:
    a, b, ops = compare(text, heard)
    found, wanted, said = [], "", ""
    for op, i1, i2, j1, j2 in ops:
        want, got = _join(a[i1:i2]), _join(b[j1:j2])
        if any(c.isdigit() for c in got):  # the listener writes numbers as figures
            continue
        wanted, said = wanted + want, said + got
        if op == "equal":
            continue
        if len(got) - len(want) >= EXTRA:
            found.append("extra words")
        elif len(want) - len(got) >= EXTRA:
            found.append("missing words")
        elif min(len(want), len(got)) >= EXTRA and SequenceMatcher(None, want, got, autojunk=False).ratio() < ALIKE:
            found.append("other words")
    if SequenceMatcher(None, wanted, said, autojunk=False).ratio() < AGREE:
        found.append("too different")
    if any(y.start - x.end > HOLE for x, y in zip(heard, heard[1:])):
        found.append("a hole")
    return found


def stray(wave: np.ndarray, heard: list[Word], reach: float = 1.0) -> bool:
    """Is there sound well before the first word or well after the last? The wave comes trimmed."""
    return not heard or heard[0].start > reach or len(wave) / RATE - heard[-1].end > reach


def boundaries(runs: list[str], heard: list[Word]) -> list[tuple[float, float]] | None:
    """Between every two runs, the time the cut may fall in; None when a run's edge was not heard."""
    a, _, ops = compare(" ".join(runs), heard)
    match = {}
    for op, i1, i2, j1, j2 in ops:
        if op == "equal" or i2 - i1 == j2 - j1:  # a misheard word still stands in its place
            match.update({i1 + k: j1 + k for k in range(i2 - i1)})
    out, at = [], 0
    for run in runs[:-1]:
        at += len(words(run))
        if at - 1 not in match or at not in match or match[at] != match[at - 1] + 1:
            return None
        out.append((heard[match[at - 1]].end, heard[match[at]].start))
    return out


def split(wave: np.ndarray, gaps: list[tuple[float, float]]) -> list[np.ndarray]:
    size, cuts = int(0.05 * RATE), [0]
    for end, start in gaps:
        low, high = max(cuts[-1], int((end - 0.12) * RATE)), int((start + 0.12) * RATE)
        spots = range(low, max(low + 1, min(high, len(wave)) - size), size // 5)
        cuts.append(min(spots, key=lambda s: float(np.square(wave[s : s + size]).sum())) + size // 2)
    return [wave[a:b] for a, b in zip(cuts, cuts[1:] + [len(wave)])]


def whisper(model: str = "large-v3-turbo"):
    """Loads the listener on the first call."""
    state = {}

    def hear(wave: np.ndarray) -> list[Word]:
        if not state:
            from faster_whisper import WhisperModel

            state["model"] = WhisperModel(model, device="cpu", compute_type="int8")
        import soxr

        pieces, _ = state["model"].transcribe(soxr.resample(wave, RATE, 16000), language="ar", beam_size=5,
                                              word_timestamps=True, condition_on_previous_text=False, vad_filter=True)
        try:
            return [Word(w.word, w.start, w.end) for p in pieces for w in p.words if words(w.word)]
        except IndexError:  # the listener's own fault on a piece without words; read again from another seed
            return []

    return hear
