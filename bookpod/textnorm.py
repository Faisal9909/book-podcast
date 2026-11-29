"""Text forms every check relies on."""
import re

# U+064B..U+0652 harakat, U+0670 dagger alef, U+0640 tatweel
_MARKS = re.compile("[ً-ْٰـ]")
_WORD = re.compile(r"[ﷺﷻ]|[^\W_]+")


def strip_diacritics(text: str) -> str:
    return _MARKS.sub("", text)


def words(text: str) -> list[str]:
    """Words and numbers in order, without diacritics or punctuation."""
    return _WORD.findall(strip_diacritics(text))
