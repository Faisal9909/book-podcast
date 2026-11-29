"""The one stop for the owner: short numbered batches of doubtful words.

A doubt is known by its page, word and surroundings, never by its position, so a decision cannot
land on another word when a page is saved again. Numbers are given once and not reused.
"""
import re
from dataclasses import asdict, dataclass

from .store import Book, read_json, write_json

DOUBT = re.compile(r"⟦([^⟧|⟦]*)(?:\|([^⟧⟦]*))?⟧")
DANGER = {"آية": 0, "حديث": 1, "علم": 2, "رقم": 2}
AS_IS = "كما هي"
CONTEXT = 60  # characters on each side


@dataclass
class Doubt:
    n: int
    page: int
    word: str
    kind: str
    context: str
    batch: int = 0  # the batch it was shown in; 0 when not shown yet
    decision: str | None = None
    present: bool = True

    @property
    def key(self) -> tuple:
        return (self.page, self.word, self.kind, self.context)


def plain(text: str) -> str:
    return DOUBT.sub(lambda m: m.group(1), text)


def _marks(page: int, text: str):
    """(match, key) of every mark; equal keys on a page are told apart by their count."""
    seen = {}
    for m in DOUBT.finditer(text):
        before, after = plain(text[: m.start()]), plain(text[m.end() :])
        context = " ".join((before[-CONTEXT:] + m.group(1) + after[:CONTEXT]).split())
        key = (page, m.group(1), m.group(2) or "", context)
        seen[key] = seen.get(key, 0) + 1
        yield m, key, seen[key]


def _load(book: Book) -> list[Doubt]:
    """The kept doubts, brought up to date with the marks now in the pages."""
    doubts = [Doubt(**d) for d in read_json(book.dir / "doubts.json", [])]
    by_key: dict[tuple, list[Doubt]] = {}
    for d in doubts:
        by_key.setdefault(d.key, []).append(d)
    present = set()
    new = []
    for page in book.pages_done():
        for _, key, count in _marks(page, book.page(page)):
            same = by_key.get(key, [])
            if count <= len(same):
                present.add(id(same[count - 1]))
            else:
                new.append(Doubt(0, *key))
    for d in doubts:
        d.present = id(d) in present
    new.sort(key=lambda d: (DANGER.get(d.kind, 3), d.page))
    for n, d in enumerate(new, len(doubts) + 1):
        d.n = n
    return doubts + new


def _save(book: Book, doubts: list[Doubt]) -> None:
    write_json(book.dir / "doubts.json", [asdict(d) for d in doubts])


def next_items(book: Book, size: int = 10, max_batches: int = 3) -> list[Doubt]:
    """The batch on show while none of it is answered, else the next one."""
    doubts = _load(book)
    last = max((d.batch for d in doubts), default=0)
    current = [d for d in doubts if d.batch == last and d.present] if last else []
    if not current or any(d.decision is not None for d in current):
        waiting = [d for d in doubts if not d.batch and d.present]
        waiting.sort(key=lambda d: (DANGER.get(d.kind, 3), d.n))
        current = waiting[:size] if last < max_batches else []
        for d in current:
            d.batch = last + 1
    _save(book, doubts)
    return current


def resolve(book: Book, n: int, decision: str) -> None:
    """`decision` is the right word, or AS_IS."""
    doubts = _load(book)
    match = next((d for d in doubts if d.n == n and d.present), None)
    if match is None:
        raise ValueError(f"no open doubt numbered {n}")
    match.decision = decision
    _save(book, doubts)


def close(book: Book) -> None:
    """Put the decisions into the pages; anything undecided stays as read and is counted."""
    doubts = _load(book)
    by_key: dict[tuple, list[Doubt]] = {}
    for d in doubts:
        by_key.setdefault(d.key, []).append(d)
    _save(book, doubts)
    for page in book.pages_done():
        text = book.page(page)
        pieces, at = [], 0
        for m, key, count in _marks(page, text):
            d = by_key[key][count - 1]
            pieces += [text[at : m.start()], d.word if d.decision in (None, AS_IS) else d.decision]
            at = m.end()
        if at:
            book.set_page_text(page, "".join(pieces) + text[at:])
    for d in doubts:
        d.present = False
    _save(book, doubts)


def unreviewed(book: Book) -> int:
    return sum(d.decision is None for d in _load(book))
