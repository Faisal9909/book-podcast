import json
import tempfile
import unittest
from pathlib import Path

from bookpod.carry import carry
from bookpod.store import write_json
from tests.helpers import new_book


class Carry(unittest.TestCase):
    def setUp(self):
        self.book = new_book()
        for n in (1, 2):
            write_json(self.book.episode_file(n), {"n": n, "title": f"ح{n}", "paragraphs": ["نَصٌّ", str(n)]})
        self.release, self.out = Path(tempfile.mkdtemp()), Path(tempfile.mkdtemp())
        (self.release / self.book.audio_name(1)).write_bytes(b"one")

    def test_part_of_a_book_is_refused(self):
        with self.assertRaises(SystemExit):
            carry(self.book, self.release, self.out, "https://x", length=lambda f: 1)
        self.assertFalse((self.out / f"{self.book.slug}.json").exists())

    def test_whole_book_is_listed_in_order(self):
        (self.release / self.book.audio_name(2)).write_bytes(b"second")
        (self.release / "ep002-00000000.mp3").write_bytes(b"older text")
        carry(self.book, self.release, self.out, "https://x", length=lambda f: 7)
        listed = json.loads((self.out / f"{self.book.slug}.json").read_text(encoding="utf-8"))
        self.assertEqual([e["n"] for e in listed], [1, 2])
        self.assertEqual(listed[1]["bytes"], 6)
        self.assertEqual(listed[0]["text"], "نص\n\n1")
        self.assertEqual(listed[0]["url"], f"https://x/{self.book.slug}/{self.book.audio_name(1)}")
        self.assertEqual(len(list((self.out / self.book.slug).iterdir())), 2)
        self.assertEqual(len({e["id"] for e in listed}), 2)


if __name__ == "__main__":
    unittest.main()
