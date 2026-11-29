"""The one stop for the owner: short numbered batches of doubtful words."""
import re
from dataclasses import asdict, dataclass

from .store import Book, read_json, write_json

DOUBT = re.compile(r"⟦([^⟧|]*)(?:\|([^⟧]*))?⟧")
DANGER = {"آية": 0, "حديث": 1, "علم": 2, "رقم": 2}
AS_IS = "كما هي"
CONTEXT = 60  # characters on each side


@dataclass
class Doubt:
    n: int
    page: int
    index: int  # position among the page's marks
    word: str
    kind: str
    context: str
    decision: str | None = None


def plain(text: str) -> str:
    return DOUBT.sub(lambda m: m.group(1), text)


def _file(book: Book):
    return book.dir / "doubts.json"


def _save(book: Book, doubts: list[Doubt], closed: bool) -> None:
    write_json(_file(book), {"closed": closed, "items": [asdict(d) for d in doubts]})


def _collect(book: Book) -> list[Doubt]:
    found = []
    for page in book.pages_done():
        text = book.page(page)
        for index, m in enumerate(DOUBT.finditer(text)):
            before, after = plain(text[: m.start()]), plain(text[m.end() :])
            context = " ".join((before[-CONTEXT:] + m.group(1) + after[:CONTEXT]).split())
            found.append(Doubt(0, page, index, m.group(1), m.group(2) or "", context))
    found.sort(key=lambda d: (DANGER.get(d.kind, 3), d.page, d.index))
    for n, doubt in enumerate(found, 1):
        doubt.n = n
    return found


def _load(book: Book) -> tuple[list[Doubt], bool]:
    data = read_json(_file(book), None)
    if data is None:
        doubts = _collect(book)
        _save(book, doubts, False)
        return doubts, False
    return [Doubt(**d) for d in data["items"]], data["closed"]


def next_items(book: Book, size: int = 10, max_batches: int = 3) -> list[Doubt]:
    doubts, closed = _load(book)
    if closed:
        return []
    return [d for d in doubts[: size * max_batches] if d.decision is None][:size]


def resolve(book: Book, n: int, decision: str) -> None:
    """`decision` is the right word, or AS_IS."""
    doubts, closed = _load(book)
    doubts[n - 1].decision = decision
    _save(book, doubts, closed)


def close(book: Book) -> None:
    """Put the decisions into the pages; anything undecided stays as read and is counted."""
    doubts, closed = _load(book)
    if closed:
        return
    chosen = {
        (d.page, d.index): d.word if d.decision in (None, AS_IS) else d.decision for d in doubts
    }
    for page in sorted({d.page for d in doubts}):
        index = iter(range(10**6))
        book.set_page_text(page, DOUBT.sub(lambda m: chosen[page, next(index)], book.page(page)))
    _save(book, doubts, True)


def skip_all(book: Book) -> None:
    close(book)


def unreviewed(book: Book) -> int:
    return sum(d.decision is None for d in _load(book)[0])
