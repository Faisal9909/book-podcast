"""Find a quoted verse in the mushaf, and give it back fully vowelled."""
import re
from dataclasses import dataclass, field
from pathlib import Path

from .compare import unify
from .textnorm import words

_QUOTED = re.compile(r"﴿([^﴾]*)﴾")


def verses_in(text: str) -> list[str]:
    return [v.strip() for v in _QUOTED.findall(text)]


def _keys(fragment: str) -> list[str]:
    return [unify(w) for w in words(fragment) if not w.isdigit()]


@dataclass
class Mushaf:
    vowels: list[str] = field(default_factory=list)  # every word as printed
    keys: list[str] = field(default_factory=list)
    refs: list[tuple[int, int]] = field(default_factory=list)  # (sura, aya) of each word
    starts: dict[str, list[int]] = field(default_factory=dict)

    def add(self, sura: int, aya: int, text: str) -> None:
        for word in text.split():
            key = "".join(_keys(word))
            if not key:  # a pause mark standing alone
                continue
            self.starts.setdefault(key, []).append(len(self.keys))
            self.vowels.append(word)
            self.keys.append(key)
            self.refs.append((sura, aya))

    def _span(self, fragment: str) -> range | None:
        wanted = _keys(fragment)
        if not wanted:
            return None
        for at in self.starts.get(wanted[0], []):
            if self.keys[at : at + len(wanted)] == wanted:
                return range(at, at + len(wanted))
        return None

    def find(self, fragment: str) -> list[tuple[int, int]]:
        """Verses the fragment's words run through, in order; empty when it is not in the mushaf."""
        span = self._span(fragment)
        return list(dict.fromkeys(self.refs[i] for i in span)) if span else []

    def vowelled(self, fragment: str) -> str | None:
        span = self._span(fragment)
        return " ".join(self.vowels[i] for i in span) if span else None


def load(path: Path) -> Mushaf:
    """Reads Tanzil's `sura|aya|text` lines; everything else is a comment."""
    mushaf = Mushaf()
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        parts = line.split("|", 2)
        if len(parts) == 3 and parts[0].isdigit() and parts[1].isdigit():
            mushaf.add(int(parts[0]), int(parts[1]), parts[2])
    return mushaf
