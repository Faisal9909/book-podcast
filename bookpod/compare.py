"""What a corrected page lost or gained against the machine reading."""
from collections import Counter
from dataclasses import dataclass
from difflib import SequenceMatcher

from .textnorm import words

SAME_TEXT = 0.6  # two runs this similar letter by letter are one text, read badly


@dataclass
class Run:
    kind: str  # "dropped" or "added"
    words: list[str]
    page: int


_UNIFY = str.maketrans({"ى": "ي", "أ": "ا", "إ": "ا", "آ": "ا", "ة": "ه", "ی": "ي", "ک": "ك"})


def unify(word: str) -> str:
    return word.translate(_UNIFY)


def long_runs(ocr: str, page_text: str, page: int, limit: int = 5) -> list[Run]:
    """Runs longer than `limit` words that only one side has."""
    a, b = words(ocr), words(page_text)
    matcher = SequenceMatcher(None, [unify(w) for w in a], [unify(w) for w in b], autojunk=False)
    runs = []
    for op, i1, i2, j1, j2 in matcher.get_opcodes():
        if op == "equal":
            continue
        gone, new = a[i1:i2], b[j1:j2]
        if gone and new:
            left, right = (unify("".join(side)) for side in (gone, new))
            if SequenceMatcher(None, left, right, autojunk=False).ratio() >= SAME_TEXT:
                continue
        if len(gone) > limit:
            runs.append(Run("dropped", gone, page))
        if len(new) > limit:
            runs.append(Run("added", new, page))
    return runs


def spelling_variants(texts: dict[str, str], least: int = 3) -> dict[str, dict[str, int]]:
    """Words spelled one way in some files and another way in others.

    Two real words that look alike (على / علي) share files, so a pair is reported only when one
    file uses one spelling alone and another file uses the other alone, `least` times each.
    """
    per_file = {}
    totals = {}
    for name, text in texts.items():
        for word in words(text):
            key = unify(word)
            per_file.setdefault(key, {}).setdefault(name, Counter())[word] += 1
            totals.setdefault(key, Counter())[word] += 1
    found = {}
    for key, forms in totals.items():
        if len(forms) < 2:
            continue
        alone = {next(iter(c)) for c in per_file[key].values() if len(c) == 1 and c.total() >= least}
        if len(alone) > 1:
            found[key] = dict(forms)
    return found
