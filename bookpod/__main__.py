"""python -m bookpod <command>: what the skill runs between its own reading and writing."""
import argparse
import json
import os
import shutil
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

from . import feed, pages, quran, review
from .chapters import Chapter, from_lines
from .checks import chapter_file, gates_through, spoken_differences, unverified_words
from .compare import changes
from .episodes import split
from .store import STAGES, Book, read_json, write_json
from .textnorm import words

HERE = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("BOOKPOD_DATA") or HERE.parent / "book-podcast-data")
BOOKS_BRANCH = "books"  # of this repository, checked out beside it
CODE_REPO = "Faisal9909/book-podcast"
SITE = "faisal9909.github.io/book-podcast"
WORKFLOWS = {"": "voice.yml", "gemini": "narrate.yml", "voxcpm": "vox.yml"}  # by the voice in book.json
CONFIG = HERE / "config.json"
MUSHAF = HERE / "data" / "quran-simple.txt"
IMAGES = "/tmp/bookpod-images"


@lru_cache
def _mushaf(path: Path):
    return quran.load(path)


def load_mushaf():
    return _mushaf(MUSHAF) if MUSHAF.exists() else None


def next_stage(book: Book) -> str | None:
    at = STAGES.index(book.stage) + 1
    return STAGES[at] if at < len(STAGES) else None


def cmd_start(args) -> int:
    sha = pages.sha256(args.pdf)
    book = Book.for_file(args.data, sha)
    if book is None:
        if not (args.slug and args.title and args.author and args.source):
            print("كتاب جديد: أعطِ --slug و--title و--author و--source")
            return 2
        if (args.data / "books" / args.slug).exists():
            print("هذا الاسم لكتاب آخر")
            return 2
        images = Path(args.images) / args.slug
        count = pages.render(args.pdf, images)
        book = Book.create(args.data, args.slug, args.title, args.author, sha, count, args.source)
    else:
        print("كتاب سابق، يُستأنف")
        images = Path(args.images) / book.slug
        if pages.rendered(images) != book.pages:
            pages.render(args.pdf, images)
    feed.token(args.data)
    print(f"{book.slug} {book.stage} {book.pages}")
    print(f"صور الصفحات: {images}")
    return 0


def cmd_ocr(args) -> int:
    book = Book.open(args.data, args.slug)
    images = Path(args.images) / book.slug
    if pages.rendered(images) != book.pages:
        print("لا صور للصفحات هنا؛ شغّل start على الملف")
        return 2
    print(f"بقي: {pages.read(images, book.dir / 'ocr', limit=args.limit)}")
    return 0


def cmd_status(args) -> int:
    book = Book.open(args.data, args.slug)
    print(f"المرحلة: {book.stage}")
    print(f"المرحلة التالية: {next_stage(book) or 'لا شيء'}")
    print(f"صفحات مصححة: {len(book.pages_done())} من {book.pages}")
    print(f"كلمات بلا تحقق آلي: {unverified_words(book)}")
    print(f"كلمات الحواشي: {sum(len(words(book.notes(n))) for n in book.pages_done())}")
    print(f"ما لم يُراجع: {review.unreviewed(book)}")
    print(f"المصدر: {book.source}")
    return 0


def cmd_batch(args) -> int:
    print(*Book.open(args.data, args.slug).next_batch(args.size))
    return 0


def cmd_save(args) -> int:
    book = Book.open(args.data, args.slug)
    for item in json.loads(Path(args.file).read_text(encoding="utf-8")):
        n = item["page"]
        book.mark_page(n, item["text"], item.get("notes", ""), item.get("drops"))
        edits = [[" ".join(a), " ".join(b)] for a, b in changes(book.ocr(n), review.plain(item["text"]))]
        write_json(book.dir / "edits" / f"{n:03d}.json", edits)
    print(f"صفحات مصححة: {len(book.pages_done())} من {book.pages}")
    return 0


def cmd_check(args) -> int:
    book = Book.open(args.data, args.slug)
    stage = next_stage(book)
    problems = gates_through(book, stage or STAGES[-1], load_mushaf())
    for p in problems:
        print(f"{p.stage}: {p.where}: {p.message}")
    if problems:
        print(f"لم تُجتز مرحلة {stage or STAGES[-1]}: {len(problems)}")
        return 1
    if stage is None:
        print("اكتمل الكتاب")
        return 0
    book.advance(stage)
    print(f"اجتيزت مرحلة {stage}")
    return 0


def cmd_review(args) -> int:
    book = Book.open(args.data, args.slug)
    if args.skip or args.close:
        review.close(book)
        print(f"أُغلقت المراجعة، وما لم يُراجع: {review.unreviewed(book)}")
        return 0
    for d in review.next_items(book):
        kind = f" ({d.kind})" if d.kind else ""
        print(f"{d.n}. صفحة {d.page}{kind}: «{d.word}» في: {d.context}")
    return 0


def cmd_decide(args) -> int:
    review.resolve(Book.open(args.data, args.slug), args.n, args.decision)
    return 0


def cmd_chapters(args) -> int:
    for n, c in enumerate(Book.open(args.data, args.slug).chapters(), 1):
        print(f"{n}. {c.title} (صفحات {c.pages[0]}-{c.pages[1]}، فقرات {len(c.paragraphs)})")
    return 0


def cmd_chapter(args) -> int:
    for line in Book.open(args.data, args.slug).chapters()[args.n - 1].lines():
        print(line)
    return 0


def cmd_why(args) -> int:
    for k, source, spoken in spoken_differences(Book.open(args.data, args.slug), args.n):
        print(f"سطر {k}: «{source}» صار «{spoken}»")
    return 0


def cmd_verse(args) -> int:
    mushaf = load_mushaf()
    if mushaf is None:
        print("ملف المصحف غير موجود")
        return 1
    found = mushaf.candidates(args.text)
    print("\n".join(found) if found else "لا تطابق المصحف")
    return 0 if found else 1


def cmd_episodes(args) -> int:
    book = Book.open(args.data, args.slug)
    chapters = [
        Chapter(chapter.title, from_lines(chapter_file(book, "tashkeel", n).read_text(encoding="utf-8")))
        for n, chapter in enumerate(book.chapters(), 1)
    ]
    episodes = split(chapters, read_json(CONFIG, {})["words_per_minute"])
    for old in (book.dir / "episodes").glob("ep*.json"):
        old.unlink()
    for e in episodes:
        write_json(book.episode_file(e.n), {"n": e.n, "title": e.title, "paragraphs": e.paragraphs})
        print(f"{e.n}: {round(e.minutes)} دقيقة")
    return 0


def _git(data: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(data), *args], capture_output=True, text=True).stdout.strip()


def pushed(data: Path) -> bool:
    """Whether GitHub has everything: nothing uncommitted, and the books branch there is this commit."""
    if _git(data, "status", "--porcelain"):
        return False
    _git(data, "fetch", "-q", "origin", f"+{BOOKS_BRANCH}:refs/remotes/origin/{BOOKS_BRANCH}")
    head = _git(data, "rev-parse", "-q", "--verify", "HEAD")
    return bool(head) and head == _git(data, "rev-parse", "-q", "--verify", f"origin/{BOOKS_BRANCH}")


def cmd_voice(args) -> int:
    book = Book.open(args.data, args.slug)
    if STAGES.index(book.stage) < STAGES.index("episodes"):
        print(f"المرحلة الآن {book.stage}، والتسجيل بعد episodes")
        return 1
    if not pushed(args.data):
        print(f"تغييرات الكتاب لم تُدفع إلى فرع {BOOKS_BRANCH}")
        return 1
    workflow = WORKFLOWS[book.voice]
    if not shutil.which("gh"):
        print(f"لم يبدأ التسجيل. شغّل {workflow} على main في {CODE_REPO}: slug={book.slug} episodes={args.episodes}")
        return 3
    inputs = ["-f", f"slug={book.slug}", "-f", f"episodes={args.episodes}"]
    return subprocess.run(["gh", "workflow", "run", workflow, "-R", CODE_REPO, "--ref", "main", *inputs]).returncode


def cmd_link(args) -> int:
    book = Book.open(args.data, args.slug)
    address = f"{SITE}/{feed.token(args.data)}/{book.slug}.xml"
    print(f"https://{address}")
    print(f"podcast://{address}")
    return 0


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="bookpod")
    p.add_argument("--data", type=Path, default=DATA)
    sub = p.add_subparsers(required=True)

    def command(name, func, *arguments):
        c = sub.add_parser(name)
        c.set_defaults(func=func)
        for flags, kw in arguments:
            c.add_argument(*flags, **kw)

    slug = (["slug"], {})
    number = (["n"], {"type": int})
    images = (["--images"], {"default": IMAGES})
    command("start", cmd_start, (["pdf"], {"type": Path}), (["--slug"], {}), (["--title"], {}), (["--author"], {}),
            (["--source"], {}), images)
    command("ocr", cmd_ocr, slug, images, (["--limit"], {"type": int, "default": 40}))
    command("status", cmd_status, slug)
    command("batch", cmd_batch, slug, (["--size"], {"type": int, "default": 50}))
    command("save", cmd_save, slug, (["file"], {}))
    command("check", cmd_check, slug)
    command("review", cmd_review, slug, (["--skip"], {"action": "store_true"}), (["--close"], {"action": "store_true"}))
    command("decide", cmd_decide, slug, number, (["decision"], {}))
    command("chapters", cmd_chapters, slug)
    command("chapter", cmd_chapter, slug, number)
    command("why", cmd_why, slug, number)
    command("verse", cmd_verse, (["text"], {}))
    command("episodes", cmd_episodes, slug)
    command("voice", cmd_voice, slug, (["--episodes"], {"default": "all"}))
    command("link", cmd_link, slug)
    return p


def main(argv: list[str]) -> int:
    args = parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
