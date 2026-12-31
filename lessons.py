"""The abridged lessons of a sura, cut into the requests the narrator is given.

A lesson is an episode on the books branch: "verses" says which are recited before it, and "paragraphs"
is what the narrator says. No book text is kept here."""
import json
import re
from pathlib import Path

from bookpod.narrate import shorter
from bookpod.textnorm import strip_diacritics

FIT = 230  # letters in a request


def _long(text):
    return len(strip_diacritics(text))


def lines(book, n):
    """[(text, the pause after it)] for lesson n."""
    episode = json.loads((Path(book) / "episodes" / f"ep{n:03d}.json").read_text(encoding="utf-8"))
    out = []
    for paragraph in episode["paragraphs"]:
        here = []
        for sentence in re.split(r"(?<=[.؟])\s+", paragraph.strip()):
            if here and _long(here[-1]) + _long(sentence) <= FIT:
                here[-1] += " " + sentence
            else:
                here.append(sentence)
        parts = shorter([("prose", t, "paragraph" if k == len(here) - 1 else "sentence") for k, t in enumerate(here)], FIT)
        out += [(text, pause) for _, text, pause in parts]
    return out
