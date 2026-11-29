"""Chapters and paragraphs out of the page files.

Page file: a line "@@ " starts a chapter, a line "@ " is a subheading, a blank line separates
paragraphs, and a first paragraph starting "~ " continues the last one of the page before.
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
    pages: tuple[int, int] = (0, 0)

    @property
    def text(self) -> str:
        return "\n".join(p.text for p in self.paragraphs)

    def lines(self) -> list[str]:
        """The chapter as spoken and vowelled files hold it."""
        return [f"@@ {self.title}"] + [f"@ {p.text}" if p.subhead else p.text for p in self.paragraphs]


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


def _blocks(page: str) -> list[str]:
    """Paragraphs of a page; a heading line is its own block, blank lines or not."""
    spaced = re.sub(r"(?m)^[ \t]*(@{1,2} .*)$", r"\n\1\n", page)
    blocks = (" ".join(line.strip() for line in b.splitlines()).strip() for b in re.split(r"\n\s*\n", spaced))
    return [b for b in blocks if b]


def parse(pages: list[str], book_title: str, numbers: list[int] | None = None) -> list[Chapter]:
    chapters: list[Chapter] = []
    for number, page in zip(numbers or range(1, len(pages) + 1), pages):
        for text in _blocks(page):
            if text.startswith("@@ "):
                chapters.append(Chapter(text[3:].strip(), pages=(number, number)))
                continue
            if not chapters:
                chapters.append(Chapter(book_title, pages=(number, number)))
            chapter = chapters[-1]
            chapter.pages = (chapter.pages[0], number)
            if text.startswith("@ "):
                chapter.paragraphs.append(Paragraph(text[2:].strip(), subhead=True))
            elif text.startswith("~ ") and chapter.paragraphs:
                chapter.paragraphs[-1].text += " " + text[2:].strip()
            else:
                chapter.paragraphs.append(Paragraph(text.removeprefix("~ ")))
    return chapters
