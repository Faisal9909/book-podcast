"""One book's folder: what it is, how far it got, and its pages."""
import hashlib
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

from .chapters import Chapter, parse

STAGES = ["received", "ocr", "corrected", "reviewed", "spoken", "tashkeel", "episodes", "voiced"]
FOLDERS = ["ocr", "pages", "edits", "spoken", "tashkeel", "episodes"]


def write_text(path: Path, text: str) -> None:
    """Replace the file in one move, so a cut session never leaves half of it."""
    path.parent.mkdir(parents=True, exist_ok=True)  # Git does not keep empty folders
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def write_json(path: Path, data) -> None:
    write_text(path, json.dumps(data, ensure_ascii=False, indent=1) + "\n")


def read_json(path: Path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


@dataclass
class Book:
    root: Path
    slug: str
    title: str
    author: str
    sha: str
    pages: int
    source: str = ""
    voice: str = ""  # who reads it; empty is Fasih

    @property
    def dir(self) -> Path:
        return Path(self.root) / "books" / self.slug

    # ---- opening

    @classmethod
    def create(cls, root: Path, slug: str, title: str, author: str, sha: str, pages: int, source: str = "") -> "Book":
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", slug):
            raise ValueError("the slug is small Latin letters, digits and dashes")
        book = cls(Path(root), slug, title, author, sha, pages, source)
        book.dir.mkdir(parents=True, exist_ok=False)
        for name in FOLDERS:
            (book.dir / name).mkdir()
        write_json(book.dir / "book.json", {"title": title, "author": author, "sha": sha, "pages": pages, "source": source})
        book._save_status({"stage": STAGES[0], "pages_done": []})
        return book

    @classmethod
    def open(cls, root: Path, slug: str) -> "Book":
        info = json.loads((Path(root) / "books" / slug / "book.json").read_text(encoding="utf-8"))
        return cls(Path(root), slug, info["title"], info["author"], info["sha"], info["pages"], info.get("source", ""),
                   info.get("voice", ""))

    @classmethod
    def for_file(cls, root: Path, sha: str) -> "Book | None":
        for info in sorted(Path(root).glob("books/*/book.json")):
            if read_json(info, {}).get("sha") == sha:
                return cls.open(root, info.parent.name)
        return None

    # ---- progress

    def _status(self) -> dict:
        return read_json(self.dir / "status.json", {})

    def _save_status(self, status: dict) -> None:
        write_json(self.dir / "status.json", status)

    @property
    def stage(self) -> str:
        return self._status()["stage"]

    def advance(self, stage: str) -> None:
        if STAGES.index(stage) > STAGES.index(self.stage) + 1:
            raise ValueError(f"cannot go from {self.stage} to {stage}")
        self._save_status({**self._status(), "stage": stage})

    # ---- pages

    def _page_file(self, n: int, suffix: str = ".md") -> Path:
        return self.dir / "pages" / f"{n:03d}{suffix}"

    def mark_page(self, n: int, text: str, notes: str = "", drops: list[dict] | None = None) -> None:
        if not 1 <= n <= self.pages:
            raise ValueError(f"page {n} is outside 1..{self.pages}")
        write_text(self._page_file(n), text)
        for suffix, content in ((".notes.md", notes), (".drops.json", drops)):
            if content:
                body = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False, indent=1)
                write_text(self._page_file(n, suffix), body)
            else:
                self._page_file(n, suffix).unlink(missing_ok=True)
        status = self._status()
        status["pages_done"] = sorted({*status["pages_done"], n})
        self._save_status(status)

    def page(self, n: int) -> str:
        return self._page_file(n).read_text(encoding="utf-8")

    def set_page_text(self, n: int, text: str) -> None:
        write_text(self._page_file(n), text)

    def notes(self, n: int) -> str:
        f = self._page_file(n, ".notes.md")
        return f.read_text(encoding="utf-8") if f.exists() else ""

    def drops(self, n: int) -> list[dict]:
        return read_json(self._page_file(n, ".drops.json"), [])

    def ocr(self, n: int) -> str:
        f = self.dir / "ocr" / f"{n:03d}.txt"
        return f.read_text(encoding="utf-8") if f.exists() else ""

    def pages_done(self) -> list[int]:
        return self._status()["pages_done"]

    def next_batch(self, size: int = 50) -> list[int]:
        done = set(self.pages_done())
        return [n for n in range(1, self.pages + 1) if n not in done][:size]

    def chapters(self) -> list[Chapter]:
        done = self.pages_done()
        return parse([self.page(n) for n in done], self.title, done)

    def chapter_text(self, n: int) -> str:
        return self.chapters()[n - 1].text

    # ---- episodes

    def episode_file(self, n: int) -> Path:
        return self.dir / "episodes" / f"ep{n:03d}.json"

    def episode_numbers(self) -> list[int]:
        return sorted(int(f.stem[2:]) for f in (self.dir / "episodes").glob("ep*.json"))

    def audio_name(self, n: int) -> str:
        """Named after the text too, so a recording of older text is never taken for this one."""
        return self._audio_name(n, self.voice)

    def first_audio_name(self, n: int) -> str:
        """What the episode was called before the book was given another voice."""
        return self._audio_name(n, "")

    def _audio_name(self, n: int, voice: str) -> str:
        text = "\n".join(read_json(self.episode_file(n), {})["paragraphs"])
        text += f"\n{voice}" if voice else ""
        return f"ep{n:03d}-{hashlib.sha256(text.encode()).hexdigest()[:8]}.mp3"
