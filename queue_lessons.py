"""Set what the next push records: python queue_lessons.py BOOK FIRST LAST [LESSON.PIECE ...]

Lessons FIRST to LAST are recorded whole, longest pieces first, and the pieces named are said again before them."""
import re
import sys
from pathlib import Path

from lessons import lines

book, first, last, again = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4:]
here = Path(__file__).resolve().parent.parent / "books-data/books" / book
new = {f"{n}.{i}": t for n in range(first, last + 1) for i, (t, _) in enumerate(lines(here, n))}
blocks = iter([f"{book} {' '.join(again)}" if again else "", f"{book} {' '.join(sorted(new, key=lambda k: -len(new[k])))}"])
file = Path(".github/workflows/aysar-trial.yml")
text, count = re.subn(r"(<<'END'\n).*?(\n +END\n)", lambda m: f"{m[1]}          {next(blocks)}{m[2]}", file.read_text(encoding="utf-8"), flags=re.S)
assert count == 2
file.write_text(text, encoding="utf-8")
print(len(new), "pieces, and again", again)
