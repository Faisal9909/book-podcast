"""python -m bookpod <command>: what the skill runs between its own reading and writing."""
import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from . import feed, pages, quran, review
from .chapters import Chapter, from_lines
from .checks import chapter_file, gate
from .episodes import split
from .store import STAGES, Book, read_json, write_json

HERE = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("BOOKPOD_DATA") or HERE.parent / "book-podcast-data")
CODE_REPO = "Faisal9909/book-podcast"
SITE = "faisal9909.github.io/book-podcast"
CONFIG = HERE / "config.json"
MUSHAF = HERE / "data" / "quran-simple.txt"


def load_mushaf():
    return quran.load(MUSHAF) if MUSHAF.exists() else None


def next_stage(book: Book) -> str | None:
    at = STAGES.index(book.stage) + 1
    return STAGES[at] if at < len(STAGES) else None


def cmd_start(args) -> int:
    sha = pages.sha256(args.pdf)
    book = Book.for_file(args.data, sha)
    if book is None:
        if not (args.slug and args.title and args.author):
            print("كتاب جديد: أعطِ --slug و--title و--author")
            return 2
        images = Path(args.images) / args.slug
        book = Book.create(args.data, args.slug, args.title, args.author, sha, pages.render(args.pdf, images))
    else:
        print("كتاب سابق، يُستأنف")
        images = Path(args.images) / book.slug
        if not any(images.glob("*.png")):
            pages.render(args.pdf, images)
    feed.token(args.data)
    pages.read(images, book.dir / "ocr")
    if book.stage == "received":
        book.advance("ocr")
    print(f"{book.slug} {book.stage} {book.pages}")
    print(f"صور الصفحات: {images}")
    return 0


def cmd_status(args) -> int:
    book = Book.open(args.data, args.slug)
    print(f"المرحلة: {book.stage}")
    print(f"صفحات مصححة: {len(book.pages_done())} من {book.pages}")
    print(f"المرحلة التالية: {next_stage(book) or 'لا شيء'}")
    return 0


def cmd_batch(args) -> int:
    print(*Book.open(args.data, args.slug).next_batch(args.size))
    return 0


def cmd_save(args) -> int:
    book = Book.open(args.data, args.slug)
    for item in json.loads(Path(args.file).read_text(encoding="utf-8")):
        book.mark_page(item["page"], item["text"], item.get("notes", ""), item.get("drops"))
    print(f"صفحات مصححة: {len(book.pages_done())} من {book.pages}")
    return 0


def cmd_check(args) -> int:
    book = Book.open(args.data, args.slug)
    stage = next_stage(book)
    if stage is None:
        print("اكتمل الكتاب")
        return 0
    problems = gate(book, stage, load_mushaf())
    for p in problems:
        print(f"{p.where}: {p.message}")
    if problems:
        print(f"لم تُجتز مرحلة {stage}: {len(problems)}")
        return 1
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


def cmd_verse(args) -> int:
    mushaf = load_mushaf()
    if mushaf is None:
        print("ملف المصحف غير موجود")
        return 1
    found = mushaf.vowelled(args.text)
    print(found or "لا تطابق المصحف")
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
        write_json(book.dir / "episodes" / f"ep{e.n:02d}.json", {"n": e.n, "title": e.title, "paragraphs": e.paragraphs})
        print(f"{e.n}: {round(e.minutes)} دقيقة")
    return 0


def cmd_voice(args) -> int:
    book = Book.open(args.data, args.slug)
    if STAGES.index(book.stage) < STAGES.index("episodes"):
        print(f"المرحلة الآن {book.stage}، والتسجيل بعد episodes")
        return 1
    inputs = ["-f", f"slug={book.slug}", "-f", f"episodes={args.episodes}"]
    if not shutil.which("gh"):
        print(f"شغّل voice.yml في {CODE_REPO} بالمدخلات: slug={book.slug} episodes={args.episodes}")
        return 0
    return subprocess.run(["gh", "workflow", "run", "voice.yml", "-R", CODE_REPO, *inputs]).returncode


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
    command("start", cmd_start, (["pdf"], {"type": Path}), (["--slug"], {}), (["--title"], {}), (["--author"], {}),
            (["--images"], {"default": "/tmp/bookpod-images"}))
    command("status", cmd_status, slug)
    command("batch", cmd_batch, slug, (["--size"], {"type": int, "default": 50}))
    command("save", cmd_save, slug, (["file"], {}))
    command("check", cmd_check, slug)
    command("review", cmd_review, slug, (["--skip"], {"action": "store_true"}), (["--close"], {"action": "store_true"}))
    command("decide", cmd_decide, slug, (["n"], {"type": int}), (["decision"], {}))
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
