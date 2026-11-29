"""The value of a number written in Arabic words. Words come unified (see compare.unify)."""
from .compare import unify

_FORMS = {
    0: "صفر",
    1: "واحد واحدة أحد إحدى أول أولى الأول الأولى حادي حادية",
    2: "اثنان اثنين اثنتان اثنتين اثنا اثني اثنتا اثنتي ثان ثاني ثانية",
    3: "ثلاث ثلاثة ثالث ثالثة", 4: "أربع أربعة رابع رابعة", 5: "خمس خمسة خامس خامسة",
    6: "ست ستة سادس سادسة", 7: "سبع سبعة سابع سابعة", 8: "ثمان ثماني ثمانية ثامن ثامنة",
    9: "تسع تسعة تاسع تاسعة", 10: "عشر عشرة عاشر عاشرة",
    20: "عشرون عشرين", 30: "ثلاثون ثلاثين", 40: "أربعون أربعين", 50: "خمسون خمسين", 60: "ستون ستين",
    70: "سبعون سبعين", 80: "ثمانون ثمانين", 90: "تسعون تسعين",
    100: "مئة مائة", 200: "مئتان مئتين مئتا مئتي مائتان مائتين مائتا مائتي",
    1000: "ألف آلاف ألفا", 2000: "ألفان ألفين ألفي", 10**6: "مليون ملايين مليونا", 10**9: "مليار مليارات مليارا",
}
_ADVERBS = "أولا ثانيا ثالثا رابعا خامسا سادسا سابعا ثامنا تاسعا عاشرا".split()
_HUNDREDS = "ثلاث أربع خمس ست سبع ثمان تسع".split()

VALUES: dict[str, int] = {}
for _n, _words in _FORMS.items():
    for _w in _words.split():
        VALUES[unify(_w)] = _n
for _n, _w in enumerate(_ADVERBS, 1):
    VALUES[unify(_w)] = _n
for _n, _w in enumerate(_HUNDREDS, 3):
    for _tail in ("مئة", "مائة"):
        VALUES[unify(_w + _tail)] = _n * 100
for _tail in ("مئة", "مائة"):
    VALUES[unify("ثماني" + _tail)] = 800

_PREFIXES = ["", "و", "ال", "وال", "ب", "وب", "بال", "وبال", "ل", "ول", "لل", "ولل", "ك", "كال", "ف", "فال"]
SCALES = {1000, 10**6, 10**9}


def _lookup(word: str) -> int | None:
    for prefix in _PREFIXES:
        if word.startswith(prefix) and word[len(prefix) :] in VALUES:
            return VALUES[word[len(prefix) :]]
    return None


def value(tokens: list[str]) -> int | None:
    """The number these words say, or None when any of them is not part of a number."""
    if not tokens:
        return None
    total = current = 0
    last = None
    for token in tokens:
        v = _lookup(token)
        if v is None:
            return None
        if v in SCALES:
            total += max(current, 1) * v
            current = 0
        elif v == 100 and last is not None and 3 <= last <= 9:
            current += last * 100 - last
        else:
            current += v
        last = v
    return total + current
