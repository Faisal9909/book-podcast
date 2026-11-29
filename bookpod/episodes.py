"""Chapters into episodes of 15 to 30 minutes where the book allows it."""
from dataclasses import dataclass

from .chapters import Chapter, Paragraph

LOW, HIGH, SHORT = 15, 30, 5  # minutes


@dataclass
class Episode:
    n: int
    title: str
    paragraphs: list[str]
    minutes: float


def _minutes(paragraphs: list[Paragraph], wpm: float) -> float:
    return sum(len(p.text.split()) for p in paragraphs) / wpm


def _cut(paragraphs: list[Paragraph], wpm: float) -> list[list[Paragraph]]:
    """Pieces of at most HIGH minutes: cut before the last subheading past LOW, else at a paragraph."""
    pieces, rest = [], paragraphs
    while _minutes(rest, wpm) > HIGH:
        total, at_subhead, at_paragraph = 0.0, None, None
        for i, p in enumerate(rest):
            if i and LOW <= total <= HIGH:
                if p.subhead:
                    at_subhead = i
                # leave the tail long enough to be an episode of its own when possible
                if _minutes(rest[i:], wpm) >= LOW or at_paragraph is None:
                    at_paragraph = i
            total += len(p.text.split()) / wpm
        cut = at_subhead or at_paragraph
        if cut is None:  # one paragraph longer than an episode: keep it whole
            total, cut = 0.0, 0
            while cut < len(rest) and total < LOW:
                total += len(rest[cut].text.split()) / wpm
                cut += 1
            if cut >= len(rest):
                break
        pieces.append(rest[:cut])
        rest = rest[cut:]
    return pieces + [rest]


def _joined(chapters: list[Chapter], wpm: float) -> list[Chapter]:
    """A chapter under SHORT minutes goes with the next one; the last goes with the one before."""
    out: list[Chapter] = []
    for chapter in chapters:
        if out and _minutes(out[-1].paragraphs, wpm) < SHORT:
            last = out[-1]
            out[-1] = Chapter(f"{last.title}، {chapter.title}", last.paragraphs + chapter.paragraphs)
        else:
            out.append(chapter)
    if len(out) > 1 and _minutes(out[-1].paragraphs, wpm) < SHORT:
        last = out.pop()
        out[-1] = Chapter(f"{out[-1].title}، {last.title}", out[-1].paragraphs + last.paragraphs)
    return out


def split(chapters: list[Chapter], wpm: float) -> list[Episode]:
    episodes: list[Episode] = []
    for chapter in _joined(chapters, wpm):
        pieces = _cut(chapter.paragraphs, wpm)
        for k, piece in enumerate(pieces, 1):
            title = chapter.title if len(pieces) == 1 else f"{chapter.title} ({k})"
            episodes.append(Episode(len(episodes) + 1, title, [p.text for p in piece], _minutes(piece, wpm)))
    return episodes
