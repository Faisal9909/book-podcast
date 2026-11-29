"""Gates: a stage is passed only when its list of problems is empty.

Problems name places and counts, never the book's words, so they can appear in public logs.
"""
import re
from dataclasses import dataclass
from difflib import SequenceMatcher

from .chapters import from_lines
from .compare import SAME_TEXT, Run, long_runs, spelling_variants, unify
from .quran import Mushaf, verses_in
from .review import DOUBT, plain
from .store import Book, read_json
from .textnorm import strip_diacritics, words

GONE = {"header", "footnote", "figure", "question", "latin"}  # why a run may be dropped
MISSED = {"unread"}  # why a page may hold a run the machine reading lacks
SPELLING_BLOCK = 10  # pages compared as one unit
UNSPOKEN = re.compile(r"[0-9٠-٩۰-۹()\[\]{}ﷺﷻA-Za-z]")
MARK = re.compile("[ً-ْٰ]")
ARABIC_LETTERS = re.compile("[ء-غف-ي]")


@dataclass
class Problem:
    stage: str
    where: str
    message: str


def gate(book: Book, stage: str, mushaf: Mushaf | None = None) -> list[Problem]:
    check = {
        "corrected": _corrected,
        "reviewed": _reviewed,
        "spoken": _spoken,
        "tashkeel": _tashkeel,
        "episodes": _episodes,
        "voiced": _voiced,
    }.get(stage)
    return [Problem(stage, where, message) for where, message in check(book, mushaf)] if check else []


# ---------------------------------------------------------------- corrected


def _covered(run: Run, drops: list[dict]) -> bool:
    allowed = GONE if run.kind == "dropped" else MISSED
    text = unify("".join(run.words))
    for drop in drops:
        reason_text = unify("".join(words(drop.get("text", ""))))
        if drop.get("reason") not in allowed or not reason_text:
            continue
        match = SequenceMatcher(None, text, reason_text, autojunk=False)
        shared = sum(b.size for b in match.get_matching_blocks())
        if shared / len(text) >= SAME_TEXT:
            return True
    return False


def _corrected(book: Book, mushaf: Mushaf | None):
    done = set(book.pages_done())
    blocks = {}
    for n in range(1, book.pages + 1):
        where = f"صفحة {n}"
        if n not in done:
            yield where, "لم تُصحح"
            continue
        text = plain(book.page(n))
        blocks[(n - 1) // SPELLING_BLOCK] = blocks.get((n - 1) // SPELLING_BLOCK, "") + "\n" + text
        drops = book.drops(n)
        for run in long_runs(book.ocr(n), text + "\n" + book.notes(n), n):
            if not _covered(run, drops):
                label = "ساقط" if run.kind == "dropped" else "مضاف"
                yield where, f"{label} بلا سبب مسجل: {len(run.words)} كلمات"
    accepted = set(read_json(book.dir / "spelling.json", []))
    for key in spelling_variants({str(b): t for b, t in blocks.items()}):
        if key not in accepted:
            yield "الكتاب", "كلمة برسمين في صفحات مختلفة"
    yield from _verses(book, mushaf)


def _verses(book: Book, mushaf: Mushaf | None):
    for n, chapter in enumerate(book.chapters(), 1):
        for k, verse in enumerate(verses_in(plain(chapter.text)), 1):
            where = f"فصل {n}، آية مقتبسة {k}"
            if mushaf is None:
                yield where, "ملف المصحف غير موجود"
            elif not mushaf.find(verse):
                yield where, "لا تطابق المصحف"


# ---------------------------------------------------------------- reviewed


def _reviewed(book: Book, mushaf: Mushaf | None):
    for n in book.pages_done():
        left = len(DOUBT.findall(book.page(n)))
        if left:
            yield f"صفحة {n}", f"كلمات موسومة بلا قرار: {left}"


# ---------------------------------------------------------------- spoken and tashkeel


def chapter_file(book: Book, folder: str, n: int):
    return book.dir / folder / f"ch{n:02d}.md"


def _read(book: Book, folder: str, n: int) -> str | None:
    f = chapter_file(book, folder, n)
    return f.read_text(encoding="utf-8") if f.exists() else None


def _in_order(needles: list[str], hay: list[str]) -> bool:
    it = iter(hay)
    return all(any(n == h for h in it) for n in needles)


def _changed_words(source: str, spoken: str) -> int:
    """Places where the spoken text differs by more than spelling out a number or a symbol."""
    a, b = words(source), words(spoken)
    ua, ub = [unify(w) for w in a], [unify(w) for w in b]
    changed = 0
    for op, i1, i2, j1, j2 in SequenceMatcher(None, ua, ub, autojunk=False).get_opcodes():
        if op == "equal":
            continue
        plain_words = [u for w, u in zip(a[i1:i2], ua[i1:i2]) if not UNSPOKEN.search(w)]
        expands = len(plain_words) < i2 - i1
        if not expands or not _in_order(plain_words, ub[j1:j2]):
            changed += 1
    return changed


def _spoken(book: Book, mushaf: Mushaf | None):
    for n, chapter in enumerate(book.chapters(), 1):
        where = f"فصل {n}"
        spoken = _read(book, "spoken", n)
        if spoken is None:
            yield where, "لا نص منطوق"
            continue
        if not spoken.startswith("@@ "):
            yield where, "عنوان الفصل ليس أول سطر"
            continue
        left = len(UNSPOKEN.findall(spoken))
        if left:
            yield where, f"رموز لا تُنطق: {left}"
        changed = _changed_words(chapter.title + "\n" + chapter.text, spoken)
        if changed:
            yield where, f"مواضع تغيّر لفظها: {changed}"
        wrong = sum(mushaf is None or mushaf.vowelled(v) != v for v in verses_in(spoken))
        if wrong:
            yield where, f"آيات ليست بنص المصحف المشكّل: {wrong}"


def _tashkeel(book: Book, mushaf: Mushaf | None):
    for n in range(1, len(book.chapters()) + 1):
        where = f"فصل {n}"
        spoken, vowelled = _read(book, "spoken", n), _read(book, "tashkeel", n)
        if spoken is None or vowelled is None:
            yield where, "لا نص مشكّل"
            continue
        if strip_diacritics(spoken).split() != strip_diacritics(vowelled).split():
            yield where, "نزع التشكيل لا يعيد النص المنطوق"
        if verses_in(spoken) != verses_in(vowelled):
            yield where, "تشكيل آية تغيّر"
        outside = re.sub(r"﴿[^﴾]*﴾", " ", vowelled)
        bare = sum(len(ARABIC_LETTERS.findall(w)) >= 3 and not MARK.search(w) for w in outside.split())
        if bare:
            yield where, f"كلمات بلا تشكيل: {bare}"


# ---------------------------------------------------------------- episodes


def vowelled_paragraphs(book: Book) -> list[str]:
    paragraphs = []
    for f in sorted((book.dir / "tashkeel").glob("ch*.md")):
        paragraphs += [p.text for p in from_lines(f.read_text(encoding="utf-8"))]
    return paragraphs


def _episodes(book: Book, mushaf: Mushaf | None):
    episodes = [read_json(f, {}) for f in sorted((book.dir / "episodes").glob("ep*.json"))]
    if not episodes:
        yield "الكتاب", "لا حلقات"
        return
    if [e["n"] for e in episodes] != list(range(1, len(episodes) + 1)):
        yield "الكتاب", "ترقيم الحلقات غير متصل"
    want, got = vowelled_paragraphs(book), sum((e["paragraphs"] for e in episodes), [])
    if want != got:
        yield "الكتاب", f"فقرات الحلقات {len(got)} لا تطابق فقرات الكتاب {len(want)}"


def _voiced(book: Book, mushaf: Mushaf | None):
    want = sorted(int(f.stem[2:]) for f in (book.dir / "episodes").glob("ep*.json"))
    left = set(want) - set(read_json(book.dir / "published.json", []))
    if left:
        yield "الكتاب", f"حلقات لم تُنشر: {len(left)} من {len(want)}"
