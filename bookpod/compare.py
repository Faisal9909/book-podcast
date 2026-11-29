"""What a corrected page lost or gained against the machine reading."""
from collections import Counter
from dataclasses import dataclass
from difflib import SequenceMatcher

from .textnorm import words

SAME_TEXT = 0.6  # two runs this similar letter by letter are one text, read badly
MOVED = 0.75  # a dropped run this similar to an added one only changed place
COMPARABLE = 0.5  # a garbled run stands for a run at least this long, word for word
NEGATIONS = {"لا", "لم", "لن", "ليس", "ليست", "غير", "ما", "الا", "دون"}

_LETTERS = str.maketrans({"ى": "ي", "أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ی": "ي", "ک": "ك"})


@dataclass
class Run:
    kind: str  # "dropped", "added", or "garbled": machine text standing where the page has other words
    words: list[str]
    page: int


def spelling_key(word: str) -> str:
    return word.translate(_LETTERS)


def unify(word: str) -> str:
    return spelling_key(word).replace("ة", "ه")


def alike(a: list[str], b: list[str]) -> float:
    left, right = unify("".join(a)), unify("".join(b))
    return SequenceMatcher(None, left, right, autojunk=False).ratio()


def changes(old: str, new: str) -> list[tuple[list[str], list[str]]]:
    """(words only in old, words that stand there in new), in order."""
    a, b = words(old), words(new)
    matcher = SequenceMatcher(None, [unify(w) for w in a], [unify(w) for w in b], autojunk=False)
    return [(a[i1:i2], b[j1:j2]) for op, i1, i2, j1, j2 in matcher.get_opcodes() if op != "equal"]


def long_runs(ocr: str, page_text: str, page: int, limit: int = 5) -> list[Run]:
    """Runs longer than `limit` words that only one side has, and any negation lost on its own."""
    dropped, added, garbled = [], [], []
    for gone, new in changes(ocr, page_text):
        if gone and new:
            if alike(gone, new) >= SAME_TEXT:
                continue
            if len(gone) > limit and COMPARABLE <= len(new) / len(gone) <= 1 / COMPARABLE:
                garbled.append((gone, new))
                continue
        if len(gone) > limit or (not new and any(unify(w) in NEGATIONS for w in gone)):
            dropped.append(gone)
        if len(new) > limit:
            added.append(new)
    dropped, added = _without_moved(dropped, added)
    pages = [Run("dropped", w, page) for w in dropped] + [Run("added", w, page) for w in added]
    for gone, new in garbled:
        pages.append(Run("garbled", new, page))
    return pages


def _without_moved(dropped: list[list[str]], added: list[list[str]]):
    added = list(added)
    kept = []
    for gone in dropped:
        match = next((new for new in added if alike(gone, new) >= MOVED), None)
        if match is None:
            kept.append(gone)
        else:
            added.remove(match)
    return kept, added


def spelling_variants(texts: dict[str, str], least: int = 3) -> dict[str, dict[str, int]]:
    """Words spelled one way in some files and another way in others.

    Two real words that look alike (على / علي) share files, so a pair is reported only when one
    file uses one spelling alone and another file uses the other alone, `least` times each.
    """
    per_file = {}
    totals = {}
    for name, text in texts.items():
        for word in words(text):
            key = spelling_key(word)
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
