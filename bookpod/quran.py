"""Find a quoted verse in the mushaf, and give it back fully vowelled."""
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from .compare import unify
from .textnorm import strip_diacritics, words

_QUOTED = re.compile(r"﴿([^﴾]*)﴾")
_ELLIPSIS = re.compile(r"\.{2,}|…")
UNMARKED = 6  # words in a row outside the brackets that make a verse


def verses_in(text: str) -> list[str]:
    """Every quoted piece in order; an ellipsis inside the brackets separates two pieces."""
    return [part.strip() for quote in _QUOTED.findall(text) for part in _ELLIPSIS.split(quote) if part.strip()]


def without_verses(text: str) -> str:
    return _QUOTED.sub(" ", text)


def balanced(text: str) -> bool:
    """Brackets open and close in turn."""
    return re.sub(r"[^﴿﴾]", "", text) == "﴿﴾" * text.count("﴿")


def _tokens(fragment: str) -> list[str]:
    return [w for w in words(fragment) if not w.isdigit()]


def _agrees(book: str, real: str) -> bool:
    """Whether a printed word can be the mushaf's word: a bare alef stands for any hamza, ى and ي and
    ة and ه interchange, but a written hamza is meant."""
    if len(book) != len(real):
        return False
    return all(
        b == r
        or (b in "اٱ" and r in "اأإآٱ")
        or {b, r} == {"ى", "ي"}
        or {b, r} == {"ة", "ه"}
        for b, r in zip(book, real)
    )


@dataclass
class Mushaf:
    vowels: list[str] = field(default_factory=list)  # every word as printed
    plain: list[str] = field(default_factory=list)  # without its marks
    refs: list[tuple[int, int]] = field(default_factory=list)  # (sura, aya) of each word
    starts: dict[str, list[int]] = field(default_factory=dict)

    def add(self, sura: int, aya: int, text: str) -> None:
        for word in text.split():
            plain = "".join(_tokens(word))
            if not plain:  # a pause mark standing alone
                continue
            self.starts.setdefault(unify(plain), []).append(len(self.plain))
            self.vowels.append(word)
            self.plain.append(plain)
            self.refs.append((sura, aya))

    def _spans(self, tokens: list[str]) -> list[range]:
        found = []
        for at in self.starts.get(unify(tokens[0]), []) if tokens else []:
            real = self.plain[at : at + len(tokens)]
            if len(real) == len(tokens) and all(map(_agrees, tokens, real)):
                found.append(range(at, at + len(tokens)))
        return found

    def find(self, fragment: str) -> list[tuple[int, int]]:
        """Verses the fragment's first occurrence runs through; empty when it is not in the mushaf."""
        spans = self._spans(_tokens(fragment))
        return list(dict.fromkeys(self.refs[i] for i in spans[0])) if spans else []

    def candidates(self, fragment: str) -> list[str]:
        """Every different vowelled text the fragment can be."""
        spans = self._spans(_tokens(fragment))
        return list(dict.fromkeys(" ".join(self.vowels[i] for i in span) for span in spans))

    def vowelled(self, fragment: str) -> str | None:
        return next(iter(self.candidates(fragment)), None)

    def unmarked(self, text: str) -> bool:
        """Whether UNMARKED words in a row outside the brackets are the mushaf's."""
        for piece in re.split(r"﴿[^﴾]*﴾", text):
            tokens = _tokens(piece)
            if any(self._spans(tokens[i : i + UNMARKED]) for i in range(len(tokens) - UNMARKED + 1)):
                return True
        return False


def same_vowels(a: str, b: str) -> bool:
    # canonical order: a shadda and its vowel may be stored either way round
    return unicodedata.normalize("NFC", a).split() == unicodedata.normalize("NFC", b).split()


def letters(text: str) -> str:
    return unify("".join(_tokens(strip_diacritics(text))))


def load(path: Path) -> Mushaf:
    """Reads Tanzil's `sura|aya|text` lines; everything else is a comment."""
    mushaf = Mushaf()
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        parts = line.split("|", 2)
        if len(parts) == 3 and parts[0].isdigit() and parts[1].isdigit():
            mushaf.add(int(parts[0]), int(parts[1]), parts[2])
    return mushaf
