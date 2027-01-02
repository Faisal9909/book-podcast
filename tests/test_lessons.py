import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from lessons import breath, lines, numbered


def cut(*paragraphs):
    with tempfile.TemporaryDirectory() as book:
        (Path(book) / "episodes").mkdir()
        (Path(book) / "episodes/ep001.json").write_text(json.dumps({"paragraphs": paragraphs}), encoding="utf-8")
        return lines(book, 1)


class Numbered(unittest.TestCase):
    def test_every_number_starts_a_request_and_asks_for_a_stop_after_it(self):
        got = cut("وَمِنْ هِدَايَةِ الْآيَاتِ: أَوَّلًا، بَيَانُ كَذَا. ثَانِيًا، بَيَانُ كَذَا. وَهُوَ حَقٌّ. خَامِسًا، بَيَانُ كَذَا.")
        self.assertEqual([t for t, _ in got], [
            "وَمِنْ هِدَايَةِ الْآيَاتِ، أَوَّلًا: بَيَانُ كَذَا.",
            "ثَانِيًا: بَيَانُ كَذَا. وَهُوَ حَقٌّ.",
            "خَامِسًا: بَيَانُ كَذَا."])
        self.assertEqual([p for _, p in got], ["paragraph"] * 3)

    def test_numbers_above_ten(self):
        self.assertEqual([t for t, _ in cut("عَاشِرًا، كَذَا. حَادِيَ عَشَرَ، كَذَا.")], ["عَاشِرًا: كَذَا.", "حَادِيَ عَشَرَ: كَذَا."])

    def test_other_prose_is_still_joined(self):
        self.assertEqual(cut("قَالَ كَذَا. ثُمَّ قَالَ كَذَا."), [("قَالَ كَذَا. ثُمَّ قَالَ كَذَا.", "paragraph")])

    def test_numbered_names_the_last_word_of_the_number(self):
        self.assertEqual(numbered("وَمِنْ هِدَايَةِ الْآيَاتِ، أَوَّلًا: كَذَا."), 3)
        self.assertEqual(numbered("وَمِنْ هِدَايَةِ الْآيَتَيْنِ، أَوَّلًا: كَذَا."), 3)
        self.assertEqual(numbered("وَمِنْ هِدَايَةِ الْآيَةِ، أَوَّلًا: كَذَا."), 3)
        self.assertEqual(numbered("حَادِيَ عَشَرَ: كَذَا."), 1)
        self.assertIsNone(numbered("قَالَ: كَذَا."))

    def test_the_stop_is_made_half_a_second(self):
        wave = np.ones(1000, np.float32)
        wave[400:600] = 0
        out = breath(wave, [(0.4, 0.6)], 0.42, 0.58, 1000)
        self.assertEqual(len(out), 1300)
        self.assertEqual(int((out == 0).sum()), 500)
        self.assertEqual(len(breath(wave, [(0.9, 0.95)], 0.4, 0.5, 1000)), 1000)
