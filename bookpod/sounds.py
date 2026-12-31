"""Hears the sounds of a reading: is each word said with the vowels the text gives it?

Whisper writes bare letters, so a wrong vowel passes it. This listener writes sounds. The marked text
is turned into sounds, and for every vowel and doubling it is asked which is likelier in the recording:
the word as written, or the same word with that one sound changed.
"""
import json
import re
from pathlib import Path

import numpy as np

from .voice import RATE

MODEL = "MostafaMaroof/w2v-bert-2.0-arabic-phoneme-asr"
VOWEL = {"\u064e": "a", "\u064f": "u", "\u0650": "i"}
TANWEEN = {"\u064b": "a", "\u064c": "u", "\u064d": "i"}
SHADDA, SUKUN = "\u0651", "\u0652"
MARKS = {*VOWEL, *TANWEEN, SHADDA, SUKUN}
LETTER = dict(zip("ءأإؤئبتثجحخدذرزسشصضطظعغفقكلمنهوي", [
    "<", "<", "<", "<", "<", "b", "t", "^", "j", "H", "x", "d", "*", "r", "z", "s", "$", "S", "D", "T", "Z", "E",
    "g", "f", "q", "k", "l", "m", "n", "h", "w", "y"]))
SAME = {"A": "a", "AH": "a", "AA": "aa", "I": "i", "II": "ii", "U": "u", "UU": "uu", "sh": "$", "th": "^"}
# words said with a long a that is not written
HIDDEN = [("الله", "ل"), ("لله", "ل"), ("الرحمن", "م"), ("هذا", "ه"), ("هذه", "ه"), ("هذين", "ه"), ("ذلك", "ذ"),
          ("اله", "ل"), ("لكن", "ل"), ("اولئك", "ل"), ("كذلك", "ذ"), ("هؤلاء", "ه")]
SHORTS, LONGS = ("a", "i", "u"), ("aa", "ii", "uu")


def _letters(word):
    out = []
    for c in word:
        if c in MARKS:
            if out:
                out[-1][1].add(c)
        elif c == "آ":
            out += [["أ", {"\u064e"}], ["ا", set()]]
        elif c in LETTER or c in "اىة":
            out.append([c, set()])
    return out


def _wasl(letters, i):
    """An alef that only carries the start of a word: before a stopped letter, or in the article."""
    if letters[i][0] != "ا" or i + 1 >= len(letters) or letters[i][1]:
        return False
    after = letters[i + 1]
    article = after[0] == "ل" and not after[1] and i + 2 < len(letters) and SHADDA in letters[i + 2][1]
    return SUKUN in after[1] or article or (i == 0 and SHADDA in after[1])


def sounds(text: str) -> list[list[tuple[frozenset, bool, str]]]:
    """For every word its sounds: (any of these, may be missing, what may be asked about it)."""
    text = text.replace("\u0670", "").replace("\u0640", "").replace("ٱ", "ا")
    split = [x for x in (_letters(w) for w in text.split()) if x]
    out, nasal = [], False
    for w, letters in enumerate(split):
        bare = re.sub("[أإ]", "ا", "".join(c for c, _ in letters))
        hidden = next((at for stem, at in HIDDEN if re.fullmatch(f"[وفبك]?{stem}", bare)), None)
        nextwasl = w + 1 < len(split) and _wasl(split[w + 1], 0)
        word, i = [], 0

        def add(kinds, maybe=False, ask=""):
            word.append((frozenset([kinds] if isinstance(kinds, str) else kinds), maybe, ask))

        while i < len(letters):
            c, marks = letters[i]
            last = i == len(letters) - 1
            before = letters[i - 1][1] if i else set()
            if c == "ا":
                if _wasl(letters, i):
                    if i == 0:
                        third = letters[i + 2][1] if i + 2 < len(letters) else set()
                        start = "a" if letters[1][0] == "ل" else "u" if "\u064f" in third else "i"
                        add("<", True)
                        add(start, True)
                i += 1  # a long alef was added with the vowel before it
                continue
            if c == "ى" or (c in "وي" and not marks and i and (
                    ("\u064f" in before and c == "و") or ("\u0650" in before and c == "ي"))):
                i += 1
                continue
            if c == "ل" and not marks and not last and SHADDA in letters[i + 1][1]:  # the article's l is not said
                i += 1
                continue
            if c == "ة":
                add(["t", "h"], last)
            else:
                one = LETTER[c]
                double = SHADDA in marks
                kinds = {one * 2} if double else {one}
                if nasal and not word:
                    kinds = {one, one * 2}
                stopped = c == "ن" and not any(m in marks for m in (*VOWEL, *TANWEEN)) and not double
                if stopped:
                    add(["n", "m", "nn"], True)
                else:
                    if double and (one, True) in (("y", "\u0650" in before), ("w", "\u064f" in before)):
                        kinds = {one, one * 2}
                    add(kinds, False, "" if len(kinds) > 1 or not i or last else ("double" if double else "single"))
            nasal = False
            vowel = next((VOWEL[m] for m in marks if m in VOWEL), None)
            tan = next((TANWEEN[m] for m in marks if m in TANWEEN), None)
            nxt = letters[i + 1] if not last else (None, set())
            if vowel:
                long = (nxt[0] in ("ا", "ى") and vowel == "a" and not _wasl(letters, i + 1)) or (
                    not nxt[1] and ((nxt[0] == "و" and vowel == "u") or (nxt[0] == "ي" and vowel == "i")))
                rest = [x for x, _ in letters[i + 2 :]]
                if long and vowel == "u" and re.fullmatch("[وفبك]?اولئك", bare):
                    long = False  # its waw is written and not said
                if long and (not rest or rest == ["ا"]) and nextwasl:
                    add([vowel, vowel * 2])
                elif long:
                    add(vowel * 2, False, "long")
                elif c == hidden and (SHADDA in marks or not bare.endswith("لله")):
                    add(["a", "aa"])  # the listener writes this long a either way
                    hidden = None
                elif last:
                    add([vowel, vowel * 2], True, "end")
                elif vowel == "i" and nxt[0] == "ي" and SHADDA in nxt[1]:
                    add(["i", "ii"])  # iyy and iiy are one sound
                elif vowel == "u" and nxt[0] == "و" and SHADDA in nxt[1]:
                    add(["u", "uu"])  # and so are uww and uuw
                elif vowel == "a" and i == 0 and bare[1:] == "الله":
                    add(["a", "aa"])  # the listener hears the long a of the name in it
                else:
                    add(vowel, False, "short")
            elif tan:
                add([tan, tan * 2], True, "end")
                add(["n", "m", "nn"], True)
                nasal = True
            elif c == "ن" and last:
                nasal = True
            elif SUKUN in marks and not last and c not in "ن":
                word[-1] = (*word[-1][:2], "stopped" + ("|" + word[-1][2] if word[-1][2] else ""))
            i += 1
        out.append(word)
    return out


def changes(word):
    """(what, the word said wrongly) for every sound that can be asked about."""
    out = []
    for i, (kinds, _, ask) in enumerate(word):
        one = min(kinds, key=len)

        def put(*new):
            return word[:i] + [(frozenset([k]), False, "") for k in new] + word[i + 1 :]

        if ask == "short":
            out += [(f"{one}>{o}", put(o)) for o in SHORTS if o != one] + [(f"{one}>{one * 2}", put(one * 2))]
        elif ask == "long":
            out += [(f"{one}>{one[0]}", put(one[0]))] + [(f"{one}>{o}", put(o)) for o in LONGS if o != one]
        elif ask == "end":  # it may be left out at a stop, but not be another vowel
            out += [(f"{one}|>{o}", put(o)) for o in SHORTS if o != one]
        if "stopped" in ask:
            out += [(f"{one}.>{one}{o}", put(one, o)) for o in SHORTS]
        if "single" in ask:
            out.append((f"{one}>{one * 2}", put(one * 2)))
        if "double" in ask:
            out.append((f"{one}>{one[0]}", put(one[0])))
    return out


def ctc(probs: np.ndarray, line, number: dict[str, int], blank: int) -> float:
    """The log probability that the recording says the line, whatever is done with its optional sounds."""
    arcs = []
    for start in range(len(line)):
        for j in range(start, len(line)):
            arcs += [(start, j + 1, number[k]) for k in line[j][0] if k in number]
            if not line[j][1]:
                break
    start, end, token = np.array(arcs).T
    size = len(line) + 1
    by_end = {}
    for k, (_, e, t) in enumerate(arcs):
        by_end.setdefault((e, t), []).append(k)
    pairs = [(k, b) for k, (s, _, t) in enumerate(arcs) for b in by_end.get((s, t), [])]
    into, before = np.array(pairs, int).reshape(-1, 2).T
    quiet, inside, total = np.zeros(size), np.zeros(len(arcs)), 0.0
    quiet[0] = 1.0
    for row in probs:
        reach = quiet + np.bincount(end, inside, size)
        come = reach[start]
        if len(into):
            come = np.maximum(come - np.bincount(into, inside[before], len(arcs)), 0)
        quiet, inside = reach * row[blank], (inside + come) * row[token]
        scale = quiet.sum() + inside.sum()
        if scale <= 0:
            return -np.inf
        quiet, inside, total = quiet / scale, inside / scale, total + np.log(scale)
    reach = quiet + np.bincount(end, inside, size)
    done = reach[-1]
    for k in range(size - 2, -1, -1):
        if not line[k][1]:
            break
        done += reach[k]
    return float(total + np.log(done)) if done > 0 else -np.inf


def align(probs: np.ndarray, line, number: dict[str, int], blank: int) -> list[tuple[int, int] | None]:
    """The frames in which each sound of the line is said, on the likeliest path."""
    logs = np.log(np.maximum(probs, 1e-12))
    arcs = []
    for start in range(len(line)):
        for j in range(start, len(line)):
            arcs += [(start, j + 1, number[k]) for k in line[j][0] if k in number]
            if not line[j][1]:
                break
    arcs = np.array(arcs)
    start, end, token = arcs.T
    size, count = len(line) + 1, len(arcs)
    # states: a quiet one at every place, then one for every arc
    best = np.full(size + count, -np.inf)
    best[0] = 0
    back = np.zeros((len(probs), size + count), int)
    ending = [np.flatnonzero(end == k) for k in range(size)]
    for f, row in enumerate(logs):
        new = np.empty_like(best)
        for k in range(size):
            choices = np.concatenate([[k], size + ending[k]])
            at = choices[best[choices].argmax()]
            new[k], back[f, k] = best[at] + row[blank], at
        for a in range(count):
            before = [size + b for b in ending[start[a]] if token[b] != token[a]]
            choices = np.array([size + a, start[a], *before])
            at = choices[best[choices].argmax()]
            new[size + a], back[f, size + a] = best[at] + row[token[a]], at
        best = new
    last = [k for k in range(size) if all(x[1] for x in line[k:])]
    ends = np.array([*last, *(size + a for a in range(count) if end[a] in last)])
    state, said = ends[best[ends].argmax()], [None] * len(line)
    for f in range(len(probs) - 1, -1, -1):
        if state >= size:
            k = end[state - size] - 1
            said[k] = (f, said[k][1] if said[k] else f)
        state = back[f, state]
    return said


class Ear:
    def __init__(self):
        import torch
        from huggingface_hub import hf_hub_download
        from transformers import SeamlessM4TFeatureExtractor, Wav2Vec2BertForCTC

        self.torch = torch
        self.ready = SeamlessM4TFeatureExtractor(padding_value=1)  # its own settings are the ones the listener was made with
        self.model = Wav2Vec2BertForCTC.from_pretrained(MODEL).eval()
        vocab = json.loads(Path(hf_hub_download(MODEL, "vocab.json")).read_text(encoding="utf-8"))
        names = {}
        for token, n in vocab.items():
            quiet = token in ("[PAD]", "|", "sil", "[UNK]", "<s>", "</s>")
            names.setdefault("" if quiet else SAME.get(token, token), []).append(n)
        self.groups, self.names = list(names.values()), list(names)
        self.number = {k: n for n, k in enumerate(self.names)}

    def probs(self, wave: np.ndarray) -> np.ndarray:
        import soxr

        ready = self.ready(soxr.resample(np.asarray(wave, np.float32), RATE, 16000), sampling_rate=16000, return_tensors="pt")
        with self.torch.no_grad():
            p = self.model(**ready).logits[0].double().softmax(-1).numpy()
        return np.stack([p[:, [n for n in g if n < p.shape[1]]].sum(1) for g in self.groups], 1)

    def heard(self, probs) -> str:
        best = probs.argmax(1)
        return " ".join(self.names[t] for t, b in zip(best, [-1, *best[:-1]]) if t != b and self.names[t])

    def compare(self, wave: np.ndarray, text: str):
        """What was heard, the text's score a frame, and (word number, change, gain of the change)."""
        probs, said, blank = self.probs(wave), sounds(text), self.number[""]

        def score(items):
            return ctc(probs, [s for w in items for s in w], self.number, blank)

        base = score(said)
        return self.heard(probs), base / len(probs), [
            (n, what, score(said[:n] + [other] + said[n + 1 :]) - base)
            for n, word in enumerate(said) for what, other in changes(word)]

    def gap(self, wave: np.ndarray, text: str, after: int) -> tuple[float, float]:
        """The seconds in which word number `after` was last heard, and the next word first."""
        probs, said = self.probs(wave), sounds(text)
        spots = align(probs, [s for w in said for s in w], self.number, self.number[""])
        edge = sum(map(len, said[: after + 1]))
        frame = len(wave) / RATE / len(probs)
        return max(s[1] for s in spots[:edge] if s) * frame, min(s[0] for s in spots[edge:] if s) * frame
