import unittest

from bookpod.todo import missing
from tests.helpers import new_book
from bookpod.store import write_json


class Missing(unittest.TestCase):
    def book(self):
        book = new_book()
        for n in (1, 2, 3):
            write_json(book.dir / "episodes" / f"ep{n:03d}.json", {"n": n, "title": "ح", "paragraphs": []})
        return book

    def test_all_means_not_recorded_yet(self):
        book = self.book()
        self.assertEqual(missing(book, "all", [book.audio_name(1), "cover.png"]), [2, 3])

    def test_one_run_takes_no_more_than_github_allows(self):
        book = self.book()
        for n in range(4, 301):
            write_json(book.dir / "episodes" / f"ep{n:03d}.json", {"n": n, "title": "ح", "paragraphs": []})
        first = missing(book, "all", [])
        self.assertEqual(first, list(range(1, 201)))
        self.assertEqual(missing(book, "all", [book.audio_name(n) for n in first]), list(range(201, 301)))

    def test_named_episodes_are_recorded_again(self):
        book = self.book()
        self.assertEqual(missing(book, "1, 3", [book.audio_name(1)]), [1, 3])

    def test_unknown_episode_is_refused(self):
        with self.assertRaises(SystemExit):
            missing(self.book(), "9", [])

    def test_not_a_number_is_refused(self):
        with self.assertRaises(SystemExit):
            missing(self.book(), "one", [])


if __name__ == "__main__":
    unittest.main()
