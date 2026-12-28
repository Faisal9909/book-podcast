"""Hears the vowel marks: is each word said with the marks the text gives it?

Whisper writes bare letters, so a wrong vowel passes it. This listener writes marks. It is not asked
what it heard, which it often gets wrong; it is asked which is likelier in the sound, the word as
written or the same word with one mark, one long vowel or one doubling changed.
"""
import re
from dataclasses import dataclass

import numpy as np

from .voice import RATE

MODEL = "OpenVoiceOS-Model-Exports/stt_ar_fastconformer_hybrid_large_pcd_v1.0_onnx"
FATHA, DAMMA, KASRA, SHADDA, SUKUN = "\u064e", "\u064f", "\u0650", "\u0651", "\u0652"
SHORT = FATHA + DAMMA + KASRA
TANWEEN = "\u064b\u064c\u064d"
MARKS = SHORT + TANWEEN + SHADDA + SUKUN
LONG = {FATHA: "ا", DAMMA: "و", KASRA: "ي"}
SPACE, STOPS = "▁", "،.؟"
SUN = "تثدذرزسشصضطظلن"


def tidy(text: str) -> str:
    """One order for marks: the doubling first, and an n-mark before its alef."""
    text = text.replace("\u0670", "").replace("\u0640", "").replace("ٱ", "ا")
    text = re.sub(f"([{SHORT}{TANWEEN}])({SHADDA})", r"\2\1", text)
    return re.sub(f"ا([{TANWEEN}])", r"\1ا", text)


@dataclass(frozen=True)
class Sign:
    char: str
    optional: bool = False


def signs(text: str) -> list[list[Sign]]:
    """A list of signs for every word. The listener leaves marks out freely, so they are optional."""
    out = []
    for word in tidy(text).split():
        bare = [c for c in word if c.isalpha() or c in MARKS]
        if any(c.isalpha() for c in bare):
            out.append([Sign(c, c in MARKS) for c in bare])
    return out


def changed(word: list[Sign]) -> list[tuple[str, list[Sign]]]:
    """(what was changed, the word so changed); the changed sign has to be heard, so it is not optional."""
    out = []
    letters = [i for i, s in enumerate(word) if s.char not in MARKS]
    for n, i in enumerate(letters):
        end = letters[n + 1] if n + 1 < len(letters) else len(word)
        marks = [s.char for s in word[i + 1 : end]]
        last = n == len(letters) - 1
        vowel = next((m for m in marks if m in SHORT), None)
        after = word[end].char if not last else ""
        if vowel and not last:  # a stop drops the last vowel, and then nothing can be said about it
            for other in SHORT.replace(vowel, ""):
                if after == LONG[vowel]:
                    continue
                out.append((f"{word[i].char}: {vowel}>{other}", word[: i + 1]
                            + [Sign(m, m != vowel) if m != vowel else Sign(other) for m in marks] + word[end:]))
            if after in LONG.values() and after == LONG[vowel]:
                bare = not any(s.char in MARKS for s in word[end + 1 : end + 2])
                if bare and end + 1 < len(word):
                    out.append((f"{word[i].char}: long>short", word[:end] + word[end + 1 :]))
            elif after != "ى":
                out.append((f"{word[i].char}: short>long", word[:end] + [Sign(LONG[vowel])] + word[end:]))
        elif vowel:
            for other in SHORT.replace(vowel, ""):
                out.append((f"END {word[i].char}: {vowel}>{other}", word[: i + 1]
                            + [Sign(other) if m == vowel else Sign(m, True) for m in marks]))
        if SUKUN in marks and not last:
            for other in SHORT:
                out.append((f"{word[i].char}: sukun>{other}", word[: i + 1] + [Sign(other)] + word[end:]))
        if SHADDA not in marks and vowel and 0 < n and not last:
            out.append((f"{word[i].char}: single>double", word[: i + 1] + [Sign(SHADDA)] + word[i + 1 :]))
    return out


class Listener:
    def __init__(self, vocab: dict[int, str], logits):
        self.tokens = {}
        for n, t in vocab.items():
            if t == "<blk>":
                self.blank = n
            elif not t.startswith("<"):
                self.tokens.setdefault(tidy(t)[0], []).append((n, tidy(t)))
        self.vocab, self.logits = vocab, logits

    def heard(self, probs: np.ndarray) -> str:
        best = probs.argmax(1)
        keep = [t for t, before in zip(best, [-1, *best[:-1]]) if t != before and t != self.blank]
        return "".join(self.vocab[t] for t in keep).replace(SPACE, " ").strip()

    def _arcs(self, line: list[Sign]):
        """Every way a token can cover part of the line."""
        arcs = []

        def walk(at, left, token, start):
            if not left:
                arcs.append((start, at, token))
                return
            for j in range(at, len(line)):
                if line[j].char == left[0]:
                    walk(j + 1, left[1:], token, start)
                if not line[j].optional:
                    break

        for start in range(len(line)):
            seen = set()
            for j in range(start, len(line)):
                if line[j].char not in seen:  # signs skipped before the token belong to it
                    seen.add(line[j].char)
                    for token, text in self.tokens.get(line[j].char, []):
                        walk(j + 1, text[1:], token, start)
                if not line[j].optional:
                    break
        return sorted(set(arcs))

    def score(self, probs: np.ndarray, line: list[Sign]) -> float:
        """The log probability of the line, over all its spellings in tokens (CTC)."""
        arcs = np.array(self._arcs(line))
        if not len(arcs):
            return -np.inf
        start, end, token = arcs.T
        size = len(line) + 1
        p = np.exp(probs)
        # a token right after itself needs a blank between them
        by_end = {}
        for k in range(len(arcs)):
            by_end.setdefault((end[k], token[k]), []).append(k)
        pairs = [(k, b) for k in range(len(arcs)) for b in by_end.get((start[k], token[k]), [])]
        into, before = np.array(pairs, int).reshape(-1, 2).T
        blank, inside, total = np.zeros(size), np.zeros(len(arcs)), 0.0
        blank[0] = 1.0
        for row in p:
            ended = np.bincount(end, inside, size)
            reach = blank + ended
            come = reach[start] - np.bincount(into, inside[before], len(arcs))
            blank, inside = reach * row[self.blank], (inside + np.maximum(come, 0)) * row[token]
            scale = blank.sum() + inside.sum()
            if scale <= 0:
                return -np.inf
            blank, inside, total = blank / scale, inside / scale, total + np.log(scale)
        reach = blank + np.bincount(end, inside, size)
        done = reach[-1]
        for k in range(size - 2, -1, -1):
            if not line[k].optional:
                break
            done += reach[k]
        return float(total + np.log(done)) if done > 0 else -np.inf

    def compare(self, wave: np.ndarray, text: str):
        """What was heard, the text's own score, and (word number, word, change, gain of the change)."""
        probs = self.logits(wave)
        said = signs(text)

        def line(items):
            out = []
            for word in items:
                out += [Sign(SPACE), *word, *(Sign(c, True) for c in STOPS)]
            return out

        base = self.score(probs, line(said))
        found = []
        for n, word in enumerate(said):
            for what, other in changed(word):
                gain = self.score(probs, line(said[:n] + [other] + said[n + 1 :])) - base
                found.append((n, "".join(s.char for s in word), what, gain))
        return self.heard(probs), base / len(probs), found


def listener() -> Listener:
    import onnx_asr
    import soxr

    asr = onnx_asr.load_model(MODEL).asr

    def logits(wave):
        wave = soxr.resample(np.asarray(wave, np.float32), RATE, 16000)[None]
        out, size = asr._encode(*asr._preprocessor(wave, np.array([wave.shape[1]], np.int64)))
        return np.asarray(out[0][: size[0]], np.float64)

    return Listener(asr._vocab, logits)
