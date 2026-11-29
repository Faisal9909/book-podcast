"""Gates: a stage is passed only when its list of problems is empty.

Problems name places and counts, never the book's sentences, so they can appear in public logs.
"""
import re
from dataclasses import dataclass

from .chapters import from_lines
from .compare import Run, alike, long_runs, spelling_variants, unify
from .quran import Mushaf, balanced, letters, same_vowels, verses_in, without_verses
from .review import DOUBT, plain
from .spokencheck import SIGNS, differs
from .store import STAGES, Book, read_json
from .textnorm import char_class, strip_diacritics, words

# Why the page may lack what the machine read, and why it may hold what the machine did not.
REASONS = {
    "dropped": {"header", "footnote", "figure", "question", "latin", "matter", "noise"},
    "added": {"unread"},
    "garbled": {"garbled"},
}
LABEL = {"dropped": "ساقط", "added": "مضاف", "garbled": "مخالف للقراءة الآلية"}
UNVERIFIED = {"unread", "garbled"}
SPELLING_BLOCK = 10  # pages compared as one unit
TIED = 0.5  # how like its true verse a misprinted one must be
UNSPOKEN = re.compile(r"[0-9٠-٩۰-۹()\[\]{}⟦⟧A-Za-z#*+=/\\|<>^$€£" + "".join(SIGNS) + "]")
MARK = re.compile(f"[{char_class([(0x064B, 0x0652), (0x0670, 0x0670)])}]")
ARABIC_LETTERS = re.compile("[ء-غف-ي]")


@dataclass
class Problem:
    stage: str
    where: str
    message: str


def gate(book: Book, stage: str, mushaf: Mushaf | None = None) -> list[Problem]:
    check = {
        "ocr": _ocr,
        "corrected": _corrected,
        "reviewed": _reviewed,
        "spoken": _spoken,
        "tashkeel": _tashkeel,
        "episodes": _episodes,
        "voiced": _voiced,
    }.get(stage)
    return [Problem(stage, where, message) for where, message in check(book, mushaf)] if check else []


def gates_through(book: Book, stage: str, mushaf: Mushaf | None = None) -> list[Problem]:
    """Every gate up to `stage`: an edit may have broken one already passed."""
    return sum((gate(book, s, mushaf) for s in STAGES[: STAGES.index(stage) + 1]), [])


# ---------------------------------------------------------------- ocr and corrected


def _ocr(book: Book, mushaf: Mushaf | None):
    have = {int(f.stem) for f in (book.dir / "ocr").glob("*.txt")}
    left = [n for n in range(1, book.pages + 1) if n not in have]
    if left:
        yield f"صفحة {left[0]}", f"صفحات بلا قراءة آلية: {len(left)}"


class _Reasons:
    """The page's recorded reasons; every word of them explains one difference only."""

    def __init__(self, drops: list[dict]):
        self.texts = [(d.get("reason"), [unify(w) for w in words(d.get("text", ""))]) for d in drops]

    def explain(self, run: Run) -> bool:
        wanted = [unify(w) for w in run.words]
        for reason, text in self.texts:
            if reason not in REASONS[run.kind]:
                continue
            for at in range(len(text) - len(wanted) + 1):
                if text[at : at + len(wanted)] == wanted:
                    text[at : at + len(wanted)] = [None] * len(wanted)
                    return True
        return False


def _corrected(book: Book, mushaf: Mushaf | None):
    done = set(book.pages_done())
    blocks: dict[int, str] = {}
    for n in range(1, book.pages + 1):
        where = f"صفحة {n}"
        if n not in done:
            yield where, "لم تُصحح"
            continue
        text = plain(book.page(n))
        block = (n - 1) // SPELLING_BLOCK
        blocks[block] = blocks.get(block, "") + "\n" + text
        reasons = _Reasons(book.drops(n))
        for run in long_runs(book.ocr(n), text + "\n" + book.notes(n), n):
            if not reasons.explain(run):
                yield where, f"{LABEL[run.kind]} بلا سبب مسجل: {len(run.words)} كلمات"
    accepted = set(read_json(book.dir / "spelling.json", []))
    for key, forms in spelling_variants({str(b): t for b, t in blocks.items()}).items():
        if key not in accepted:
            places = "، ".join(
                f"{b * SPELLING_BLOCK + 1}-{(b + 1) * SPELLING_BLOCK}"
                for b, t in blocks.items()
                if set(words(t)) & set(forms)
            )
            yield f"صفحات {places}", f"كلمة برسمين، مفتاحها «{key}»"
    yield from _verses(book, mushaf)


def candidates(book: Book, mushaf: Mushaf, verse: str) -> list[str]:
    """Vowelled texts a quoted verse can be, through verses.json when the print differs."""
    for tie in read_json(book.dir / "verses.json", []):
        if letters(tie["text"]) == letters(verse) and alike(words(tie["text"]), words(tie["mushaf"])) >= TIED:
            return mushaf.candidates(tie["mushaf"])
    return mushaf.candidates(verse)


def _verses(book: Book, mushaf: Mushaf | None):
    for n, chapter in enumerate(book.chapters(), 1):
        text = plain(chapter.text)
        if not balanced(text):
            yield f"فصل {n}", "قوسا آية بلا توازن"
        if mushaf is not None:
            for k, paragraph in enumerate(chapter.paragraphs, 1):
                if mushaf.unmarked(plain(paragraph.text)):
                    yield f"فصل {n}، فقرة {k}", "آية خارج القوسين ﴿ ﴾"
        for k, verse in enumerate(verses_in(text), 1):
            where = f"فصل {n}، آية مقتبسة {k}"
            if mushaf is None:
                yield where, "ملف المصحف غير موجود"
            elif not candidates(book, mushaf, verse):
                yield where, "لا تطابق المصحف"


def unverified_words(book: Book) -> int:
    """Words of the pages that rest on the reader's eyes alone."""
    return sum(
        len(words(d.get("text", "")))
        for n in book.pages_done()
        for d in book.drops(n)
        if d.get("reason") in UNVERIFIED
    )


# ---------------------------------------------------------------- reviewed


def _reviewed(book: Book, mushaf: Mushaf | None):
    for n in book.pages_done():
        text = book.page(n)
        left = len(DOUBT.findall(text)) or len(re.findall("[⟦⟧]", text))
        if left:
            yield f"صفحة {n}", f"كلمات موسومة بلا قرار: {left}"


# ---------------------------------------------------------------- spoken and tashkeel


def chapter_file(book: Book, folder: str, n: int):
    return book.dir / folder / f"ch{n:03d}.md"


def _lines(book: Book, folder: str, n: int) -> list[str] | None:
    f = chapter_file(book, folder, n)
    if not f.exists():
        return None
    return [line.strip() for line in f.read_text(encoding="utf-8").splitlines() if line.strip()]


def _rank(line: str) -> int:
    return 2 if line.startswith("@@ ") else 1 if line.startswith("@ ") else 0


def accepted_readings(book: Book, n: int) -> frozenset:
    pairs = read_json(book.dir / "spoken" / f"ch{n:03d}.ok.json", [])
    return frozenset((" ".join(words(p["source"])), " ".join(words(p["spoken"]))) for p in pairs)


def spoken_differences(book: Book, n: int):
    """(line number, source words, spoken words) of chapter n, for the session working on it."""
    source, spoken = book.chapters()[n - 1].lines(), _lines(book, "spoken", n) or []
    accepted = accepted_readings(book, n)
    for k, (a, b) in enumerate(zip(source, spoken), 1):
        for pair in differs(without_verses(a), without_verses(b), accepted):
            yield (k, *pair)


def _spoken(book: Book, mushaf: Mushaf | None):
    for n, chapter in enumerate(book.chapters(), 1):
        source, spoken = chapter.lines(), _lines(book, "spoken", n)
        if spoken is None:
            yield f"فصل {n}", "لا نص منطوق"
            continue
        if not spoken or _rank(spoken[0]) != 2:
            yield f"فصل {n}", "عنوان الفصل ليس أول سطر"
            continue
        if [_rank(s) for s in spoken] != [_rank(s) for s in source]:
            yield f"فصل {n}", f"الأسطر {len(spoken)} لا تتبع عنوان الفصل وفقراته {len(source)}"
            continue
        for k, line in enumerate(spoken, 1):
            left = len(UNSPOKEN.findall(line))
            if left:
                yield f"فصل {n}، سطر {k}", f"رموز لا تُنطق: {left}"
        for k, _, _ in spoken_differences(book, n):
            yield f"فصل {n}، سطر {k}", "لفظ تغيّر"
        for k, (a, b) in enumerate(zip(source, spoken), 1):
            if not balanced(b) or not _same_verses(book, mushaf, verses_in(a), verses_in(b)):
                yield f"فصل {n}، سطر {k}", "آية ليست بنص المصحف المشكّل"


def _same_verses(book: Book, mushaf: Mushaf | None, printed: list[str], said: list[str]) -> bool:
    if len(printed) != len(said):
        return False
    return not printed or (
        mushaf is not None
        and all(any(same_vowels(s, c) for c in candidates(book, mushaf, p)) for p, s in zip(printed, said))
    )


def _tashkeel(book: Book, mushaf: Mushaf | None):
    for n in range(1, len(book.chapters()) + 1):
        spoken, vowelled = _lines(book, "spoken", n), _lines(book, "tashkeel", n)
        if spoken is None or vowelled is None:
            yield f"فصل {n}", "لا نص مشكّل"
            continue
        if len(spoken) != len(vowelled):
            yield f"فصل {n}", f"الأسطر {len(vowelled)} لا تساوي أسطر النص المنطوق {len(spoken)}"
            continue
        for k, (a, b) in enumerate(zip(spoken, vowelled), 1):
            where = f"فصل {n}، سطر {k}"
            if strip_diacritics(a).split() != strip_diacritics(b).split():
                yield where, "نزع التشكيل لا يعيد النص المنطوق"
            if not same_vowels("﴾".join(verses_in(a)), "﴾".join(verses_in(b))):
                yield where, "تشكيل آية تغيّر"
            bare = sum(
                len(ARABIC_LETTERS.findall(w)) >= 3 and not MARK.search(w) for w in without_verses(b).split()
            )
            if bare:
                yield where, f"كلمات بلا تشكيل: {bare}"


# ---------------------------------------------------------------- episodes


def vowelled_paragraphs(book: Book) -> list[str]:
    files = sorted((book.dir / "tashkeel").glob("ch*.md"), key=lambda f: int(f.stem[2:]))
    return [p.text for f in files for p in from_lines(f.read_text(encoding="utf-8"))]


def _episodes(book: Book, mushaf: Mushaf | None):
    numbers = book.episode_numbers()
    if not numbers:
        yield "الكتاب", "لا حلقات"
        return
    if numbers != list(range(1, len(numbers) + 1)):
        yield "الكتاب", "ترقيم الحلقات غير متصل"
    want = vowelled_paragraphs(book)
    got = sum((read_json(book.episode_file(n), {})["paragraphs"] for n in numbers), [])
    if want != got:
        yield "الكتاب", f"فقرات الحلقات {len(got)} لا تطابق فقرات الكتاب {len(want)}"


def _voiced(book: Book, mushaf: Mushaf | None):
    want = {book.audio_name(n) for n in book.episode_numbers()}
    left = want - set(read_json(book.dir / "published.json", []))
    if left:
        yield "الكتاب", f"حلقات لم تُنشر: {len(left)} من {len(want)}"
