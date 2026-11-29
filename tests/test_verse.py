import contextlib
import io
import unittest
from pathlib import Path
from unittest import mock

from bookpod import __main__ as cli

FATIHA = Path(__file__).with_name("fatiha.txt")


class Verse(unittest.TestCase):
    def run_main(self, text, mushaf=FATIHA):
        out = io.StringIO()
        with mock.patch.object(cli, "MUSHAF", mushaf), contextlib.redirect_stdout(out):
            return cli.main(["verse", text]), out.getvalue()

    def test_prints_the_vowelled_text(self):
        code, out = self.run_main("مالك يوم الدين")
        self.assertEqual((code, out.strip()), (0, "مَالِكِ يَوْمِ الدِّينِ"))

    def test_unknown_verse(self):
        self.assertEqual(self.run_main("ليس من القرآن")[0], 1)

    def test_no_mushaf_file(self):
        self.assertEqual(self.run_main("مالك", Path("missing.txt"))[0], 1)


if __name__ == "__main__":
    unittest.main()
