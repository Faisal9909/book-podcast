"""Text forms every check relies on."""
import re

# Written as numbers: combining marks inside a pattern get reordered by editors.
MARK_RANGES = [
    (0x0610, 0x061A),  # honorific marks above letters
    (0x064B, 0x065F),  # harakat
    (0x0670, 0x0670),  # dagger alef
    (0x06D6, 0x06DC), (0x06DF, 0x06E8), (0x06EA, 0x06ED),  # small marks of the mushaf
    (0x0640, 0x0640),  # tatweel
]
SIGN_RANGES = [(0xFD40, 0xFD4F), (0xFDFA, 0xFDFF)]  # honorifics printed as one sign


def char_class(ranges: list[tuple[int, int]]) -> str:
    return "".join(f"{chr(a)}-{chr(b)}" for a, b in ranges)


_MARKS = re.compile(f"[{char_class(MARK_RANGES)}]")
_WORD = re.compile(rf"[{char_class(SIGN_RANGES)}%]|[^\W_]+")


def strip_diacritics(text: str) -> str:
    return _MARKS.sub("", text)


def words(text: str) -> list[str]:
    """Words, numbers and honorific signs in order, without diacritics or punctuation."""
    return _WORD.findall(strip_diacritics(text))
