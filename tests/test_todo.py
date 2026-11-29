import unittest

from bookpod.todo import missing
from tests.helpers import new_book
from bookpod.store import write_json


class Missing(unittest.TestCase):
    def book(self):
        book = new_book()
        for n in (1, 2, 3):
            write_json(book.dir / "episodes" / f"ep{n:02d}.json", {"n": n, "title": "ح", "paragraphs": []})
        return book

    def test_all_means_not_recorded_yet(self):
        self.assertEqual(missing(self.book(), "all", ["ep01.mp3", "cover.png"]), [2, 3])

    def test_named_episodes_are_recorded_again(self):
        self.assertEqual(missing(self.book(), "1, 3", ["ep01.mp3"]), [1, 3])

    def test_unknown_episode_is_refused(self):
        with self.assertRaises(SystemExit):
            missing(self.book(), "9", [])


if __name__ == "__main__":
    unittest.main()
