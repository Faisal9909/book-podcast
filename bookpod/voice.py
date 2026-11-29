"""What is said by which voice, in which pieces, and which recorded piece looks wrong.

Fasih (XTTS) reads about 160 characters at a time, so text is cut where a reader would pause.
Verses go to another voice: Fasih's own page rules out reciting the Quran with it.
"""
import re
from dataclasses import dataclass
from statistics import median

from .textnorm import strip_diacritics

LIMIT = 150  # characters, diacritics included; XTTS stops at 166 for Arabic
RATE = 24000
PAUSE = {"mid": 0.03, "comma": 0.16, "sentence": 0.38, "paragraph": 0.75}  # seconds
SLOWEST, FASTEST = 0.5, 1.8  # of the voice's median speed
JUDGED = 20  # letters; a shorter piece says little about speed
SILENT = 0.1  # seconds

_LETTER = re.compile("[ء-غف-ي]")
_SENTENCE_END = re.compile(r"(?<=[.؟!؛:])\s+")
_FINAL = re.compile(r"[.؟!؛:،]$")
_VERSE = re.compile(r"﴿([^﴾]*)﴾")


@dataclass
class Segment:
    text: str
    voice: str  # "fasih" or "hamed"
    boundary: str  # the pause after it, a key of PAUSE


def _split_long(sentence: str) -> list[str]:
    """Cut one over-long sentence at a comma, else before و, else at a space; no tiny tail."""
    pieces, rest = [], sentence.strip()
    while len(rest) > LIMIT:
        window, cut = rest[: LIMIT + 1], None
        for pattern, offset in ((r"[،,]\s", 1), (r"\sو", 0), (r"\s", 0)):
            spots = [m.start() + offset for m in re.finditer(pattern, window)]
            spots = [p for p in spots if p >= LIMIT * 0.4 and len(rest) - p >= 25]
            if spots:
                cut = spots[-1]
                break
        if cut is None:
            cut = window.rfind(" ")
            cut = cut if cut > 0 else LIMIT
        pieces.append(rest[:cut].strip())
        rest = rest[cut:].strip()
    return pieces + [rest] if rest else pieces


def _prose(text: str) -> list[Segment]:
    packed: list[Segment] = []
    for sentence in _SENTENCE_END.split(text.strip()):
        parts = _split_long(sentence)
        for k, part in enumerate(parts):
            last = k == len(parts) - 1
            boundary = "sentence" if last else "comma" if part.endswith(("،", ",")) else "mid"
            before = packed[-1] if packed else None
            # short sentences are read together, so the voice sets their pauses itself
            if before and before.boundary == "sentence" and len(before.text) + 1 + len(part) <= LIMIT:
                packed[-1] = Segment(f"{before.text} {part}", "fasih", boundary)
            else:
                packed.append(Segment(part, "fasih", boundary))
    return [s for s in packed if _LETTER.search(s.text)]


def plan(text: str) -> list[Segment]:
    """Every line is a paragraph."""
    out: list[Segment] = []
    for line in (raw.strip() for raw in text.splitlines()):
        if not _LETTER.search(line):
            continue
        if not _FINAL.search(line) and not line.endswith("﴾"):
            line += "."
        segments: list[Segment] = []
        for k, piece in enumerate(_VERSE.split(line)):
            if k % 2:
                if segments:
                    segments[-1].boundary = "comma"
                if _LETTER.search(piece):
                    segments.append(Segment(piece.strip(), "hamed", "comma"))
            else:
                segments += _prose(piece)
        segments[-1].boundary = "paragraph"
        out += segments
    return out


def _letters(segment: Segment) -> int:
    return len(_LETTER.findall(strip_diacritics(segment.text)))


def suspicious(segments: list[Segment], seconds: list[float]) -> list[int]:
    """Pieces that are silent, or far faster or slower than their voice reads the rest."""
    flagged = []
    speeds = {}
    for segment, length in zip(segments, seconds):
        if length > SILENT and _letters(segment) >= JUDGED:
            speeds.setdefault(segment.voice, []).append(_letters(segment) / length)
    for i, (segment, length) in enumerate(zip(segments, seconds)):
        if length <= SILENT:
            flagged.append(i)
        elif _letters(segment) >= JUDGED:
            usual = median(speeds[segment.voice])
            if not SLOWEST <= _letters(segment) / length / usual <= FASTEST:
                flagged.append(i)
    return flagged
