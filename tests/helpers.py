import tempfile
from pathlib import Path

from bookpod.store import Book


def new_book(pages=4, **kw):
    root = Path(tempfile.mkdtemp())
    args = dict(slug="kitab", title="كتاب", author="مؤلف", sha="a" * 64, pages=pages)
    args.update(kw)
    return Book.create(root, **args)
