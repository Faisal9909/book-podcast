"""Chapters and paragraphs out of the page files.

Page file: "@@ " starts a chapter, "@ " a subheading, a blank line separates paragraphs, and a
first paragraph starting "~ " continues the last one of the page before.
"""
import re
from dataclasses import dataclass, field


@dataclass
class Paragraph:
    text: str
    subhead: bool = False


@dataclass
class Chapter:
    title: str
    paragraphs: list[Paragraph] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n".join(p.text for p in self.paragraphs)


def from_lines(text: str) -> list[Paragraph]:
    """Spoken and vowelled files: one paragraph a line, the chapter's title first as "@@ "."""
    paragraphs = []
    for line in (raw.strip() for raw in text.splitlines()):
        if line.startswith("@@ "):
            paragraphs.append(Paragraph(line[3:].strip()))
        elif line.startswith("@ "):
            paragraphs.append(Paragraph(line[2:].strip(), subhead=True))
        elif line:
            paragraphs.append(Paragraph(line))
    return paragraphs


def parse(pages: list[str], book_title: str) -> list[Chapter]:
    chapters: list[Chapter] = []
    for page in pages:
        for block in re.split(r"\n\s*\n", page):
            text = " ".join(line.strip() for line in block.splitlines()).strip()
            if not text:
                continue
            if text.startswith("@@ "):
                chapters.append(Chapter(text[3:].strip()))
                continue
            if not chapters:
                chapters.append(Chapter(book_title))
            paragraphs = chapters[-1].paragraphs
            if text.startswith("@ "):
                paragraphs.append(Paragraph(text[2:].strip(), subhead=True))
            elif text.startswith("~ ") and paragraphs:
                paragraphs[-1].text += " " + text[2:].strip()
            else:
                paragraphs.append(Paragraph(text.removeprefix("~ ")))
    return chapters
