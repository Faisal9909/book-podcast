"""The explanation with its quoted verses said by the narrator, cut into requests.

Built from the episodes on the books branch, so no book text is kept here. A verse being explained is
followed by a colon, which is what trial.py asks a stop after."""
import json
import re
from pathlib import Path

BOOK = Path("books-data/books/aysar-yasin/episodes")
_QUOTE = r"﴿([^﴾]*)﴾"


def _bare(text):
    return re.sub("[\u064b-\u0652]", "", text)


def meaning():
    _, first, second = json.loads((BOOK / "ep002.json").read_text(encoding="utf-8"))["paragraphs"]
    name = json.loads((BOOK / "ep001.json").read_text(encoding="utf-8"))["paragraphs"][2].split(":")[0]
    out = []
    for text in (first, second):
        text = text.replace("﴿يس﴾", name + ":", 1)
        words = re.sub(_QUOTE + r"(?= \S)", lambda m: m[1] + ":" if _bare(text[m.end() : m.end() + 4]).startswith(" أي") else m[1] + "،", text).split()
        words = [w + ":" if _bare(w) == "فقال" or (_bare(w) == "تعالى" and _bare(words[k + 1]) == "لأملأن") else w
                 for k, w in enumerate(words)]
        line = []
        for k, word in enumerate(words):
            here = [_bare(w) for w in words[k : k + 3]]
            new = here[0] == "أقسم" or here[:2] == ["فهم", "غافلون:"] or here[:2] == ["حق", "عليهم"] or here[0] == "فوجب"
            new = new or (here[0] == "وقوله" and k > 0) or (here[0] == "والقرآن" and here[1] == "الحكيم:")
            if new and line:
                out.append(" ".join(line))
                line = []
            line.append(word)
        out.append(" ".join(line))
    out = [t.rstrip("،") + ("" if t[-1] in ".:" else ".") for t in out]
    return out[:-1]  # what comes after the last verse is already recorded


def verse():
    """«تنزيل» said first is given a wrong ending, so a word leads into it and is cut off afterwards."""
    quote = next(re.search(_QUOTE, t)[1] for t in json.loads((BOOK / "ep001.json").read_text(encoding="utf-8"))["paragraphs"][1:] if "﴿" in t)
    lead = next(w for w in meaning() if _bare(w).startswith("وقوله تنزيل")).split()[0]
    return ["", f"{lead} {quote}."]
