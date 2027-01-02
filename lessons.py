"""The abridged lessons of a sura, cut into the requests the narrator is given.

A lesson is an episode on the books branch: "verses" says which are recited before it, and "paragraphs"
is what the narrator says. No book text is kept here."""
import json
import re
from pathlib import Path

import numpy as np

from bookpod.narrate import shorter
from bookpod.textnorm import strip_diacritics

FIT = 230  # letters in a request
STOP = 0.5  # seconds after a number such as «خامسًا»
_NUMBER = re.compile(r"^((?:.*الآي(?:ات|تين|ة)، )?(?:(?:حادي|ثاني|ثالث|رابع|خامس|سادس|سابع|ثامن|تاسع) عشر|أولا|ثانيا|ثالثا|رابعا|خامسا|سادسا|سابعا|ثامنا|تاسعا|عاشرا|عشرون))[،:]")


def _long(text):
    return len(strip_diacritics(text))


def numbered(text):
    """Which word of the text ends the number it starts with, None when it starts with none."""
    found = _NUMBER.match(strip_diacritics(text))
    return len(found[1].split()) - 1 if found else None


def _counted(sentence):
    """A number is followed by a colon, which is what trial.py asks a stop after."""
    last = numbered(sentence)
    if last is None:
        return sentence
    words = sentence.split()
    return " ".join([*words[:last], words[last].rstrip("،:") + ":", *words[last + 1 :]])


def breath(wave, rests, x, y, rate):
    """The reading with the silence between x and y, if there is one, made STOP seconds long."""
    near = [(b - a, a, b) for a, b in rests if a >= x - 0.15 and b <= y + 0.2]
    if not near or max(near)[0] >= STOP:
        return wave
    length, a, b = max(near)
    at = round((a + b) / 2 * rate)
    return np.concatenate([wave[:at], np.zeros(round((STOP - length) * rate), wave.dtype), wave[at:]])


def lines(book, n):
    """[(text, the pause after it)] for lesson n."""
    episode = json.loads((Path(book) / "episodes" / f"ep{n:03d}.json").read_text(encoding="utf-8"))
    out = []
    for paragraph in episode["paragraphs"]:
        here = []  # every number of the lessons learnt starts a request, after a longer pause
        paragraph = re.sub(r"(ال[^ ]*آ[^ ]*[تة][^ ]*): (?=أ)", r"\1، ", paragraph)
        for sentence in re.split(r"(?<=[.؟])\s+", paragraph.strip()):
            sentence = _counted(sentence)
            if numbered(sentence) is None and here and _long(here[-1]) + _long(sentence) <= FIT:
                here[-1] += " " + sentence
            else:
                here.append(sentence)
        parts = shorter([("prose", t, "paragraph" if k == len(here) - 1 or numbered(here[k + 1]) is not None else "sentence") for k, t in enumerate(here)], FIT)
        out += [(text, pause) for _, text, pause in parts]
    return out
