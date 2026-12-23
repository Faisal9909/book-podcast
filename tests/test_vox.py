import unittest
from pathlib import Path

from tests.test_feed import book_with_audio, channel

ROOT = Path(__file__).resolve().parent.parent


class Vox(unittest.TestCase):
    def test_each_voice_has_its_workflow_and_credit(self):
        from bookpod.__main__ import WORKFLOWS
        from bookpod.feed import CREDITS

        self.assertEqual(set(WORKFLOWS), set(CREDITS))
        for name in WORKFLOWS.values():
            self.assertTrue((ROOT / ".github/workflows" / name).exists(), name)

    def test_the_channel_names_the_voice_it_uses(self):
        book, audio = book_with_audio([4000])
        book.voice = "voxcpm"
        self.assertIn("VoxCPM2", channel(book, audio).find("description").text)

    def test_a_reading_is_not_repeated_when_it_is_said_again(self):
        from bookpod.vox import seeds

        first = seeds("نص")
        self.assertNotEqual(next(first), next(first))
        self.assertEqual(next(seeds("نص")), next(seeds("نص")))


if __name__ == "__main__":
    unittest.main()
