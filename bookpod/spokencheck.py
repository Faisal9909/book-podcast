"""Whether a spoken line says exactly what the page says, with numbers and signs spelled out."""
import re
from difflib import SequenceMatcher
from functools import lru_cache

from .compare import unify
from .numbers import value
from .textnorm import words

SIGNS = {
    "ﷺ": ["صلى الله عليه وسلم"], "ﷻ": ["جل جلاله"], "﵁": ["رضي الله عنه"], "﵂": ["رضي الله عنها"],
    "﵃": ["رضي الله عنهم"], "﵄": ["رضي الله عنهما"], "﵀": ["رحمه الله"], "﵇": ["عليه السلام"],
    "﷽": ["بسم الله الرحمن الرحيم"], "%": ["في المئة", "بالمئة", "في المائة", "بالمائة"],
}
BESIDE_NUMBER = {  # abbreviations, only next to a number
    "ه": ["للهجرة", "هجرية", "هجري", "من الهجرة"], "م": ["للميلاد", "ميلادية", "ميلادي"],
    "ق": ["قبل"], "ج": ["الجزء", "المجلد", "جزء"], "مج": ["المجلد", "مجلد"], "ص": ["الصفحة", "صفحة"],
    "ط": ["الطبعة", "طبعة"], "ت": ["المتوفى سنة", "توفي سنة", "المتوفى", "توفي"], "س": ["السطر", "سطر"],
    "ح": ["الحديث", "حديث"],
}
JOINED = {"و", "ب", "ل", "ك", "ف", "ال", "بال", "لل"}  # written apart from a number, said with it
FILLER = {"الي", "حتي", "فاصله", "رقم"}
NEAR = 2  # unchanged words that still belong to one change, and that are kept around it
MOST_WORDS = 12  # in one number, and in one recorded exception


def _apart(text: str) -> str:
    """Digits away from letters they are printed against."""
    return re.sub(r"(?<=[0-9٠-٩])(?=[^\W\d_])|(?<=[^\W\d_])(?=[0-9٠-٩])", " ", text)


def _phrases(options: list[str]) -> list[list[str]]:
    return [[unify(w) for w in option.split()] for option in options]


_SIGNS = {k: _phrases(v) for k, v in SIGNS.items()}
_BESIDE = {k: _phrases(v) for k, v in BESIDE_NUMBER.items()}


def _note_numbers(source: str) -> set[int]:
    """Positions, among the words, of numbers in brackets: footnote marks, which may go unsaid."""
    marked = re.sub(r"[(\[]\s*([0-9٠-٩]+)\s*[)\]]", r" noteref\1 ", source)
    return {i for i, w in enumerate(words(marked)) if w.startswith("noteref")}


def _matches(items: list[tuple[str, bool]], said: list[str]) -> bool:
    """`items`: (source word, is a footnote mark). Can `said` be a faithful reading of them?"""

    def is_number(i: int) -> bool:
        return 0 <= i < len(items) and items[i][0].isdigit()

    @lru_cache(None)
    def go(i: int, j: int) -> bool:
        if i == len(items):
            return j == len(said)
        word, note = items[i]
        if word.isdigit():
            if note and go(i + 1, j):
                return True
            start = j + 1 if j < len(said) and said[j] in FILLER else j
            for begin in {j, start}:
                for end in range(begin + 1, min(begin + MOST_WORDS, len(said)) + 1):
                    if value(said[begin:end]) == int(word) and go(i + 1, end):
                        return True
            return False
        options = list(_SIGNS.get(word, []))
        near = is_number(i - 1) or is_number(i + 1)
        key = unify(word)
        if near:
            options += _BESIDE.get(key, [])
        if any(said[j : j + len(o)] == o and go(i + 1, j + len(o)) for o in options):
            return True
        if re.search("[A-Za-z]", word):  # dropped, or written in Arabic letters
            return any(go(i + 1, j + k) for k in range(0, 3) if j + k <= len(said))
        if key in JOINED and is_number(i + 1) and go(i + 1, j):
            return True
        return j < len(said) and said[j] == key and go(i + 1, j + 1)

    return go(0, 0)


def differs(source: str, spoken: str, accepted: frozenset = frozenset()) -> list[tuple[str, str]]:
    """(source words, spoken words) wherever the spoken line says something else."""
    source = _apart(source)
    a, b = words(source), words(spoken)
    notes = _note_numbers(source)
    ua, ub = [unify(w) for w in a], [unify(w) for w in b]
    groups: list[list[int]] = []
    for op, i1, i2, j1, j2 in SequenceMatcher(None, ua, ub, autojunk=False).get_opcodes():
        if op == "equal":
            continue
        if groups and i1 - groups[-1][1] <= NEAR:
            groups[-1][1], groups[-1][3] = i2, j2
        else:
            groups.append([i1, i2, j1, j2])
    wrong = []
    for i1, i2, j1, j2 in groups:
        before, after = min(NEAR, i1, j1), min(NEAR, len(a) - i2, len(b) - j2)
        items = [(a[i], i in notes) for i in range(i1 - before, i2 + after)]
        if _matches(items, ub[j1 - before : j2 + after]):
            continue
        pair = (" ".join(a[i1:i2]), " ".join(b[j1:j2]))
        if pair in accepted and len(pair[1].split()) <= MOST_WORDS:
            continue
        wrong.append(pair)
    return wrong
