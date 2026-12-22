import unittest

import numpy as np

from bookpod.quran import Mushaf
from bookpod.reciter import NoRecitation, Reciter, joined
from bookpod.voice import RATE


def reciter(times):
    mushaf = Mushaf()
    mushaf.add(2, 1, "بِسْمِ اللَّهِ الرَّحْمَٰنِ الرَّحِيمِ الم")
    mushaf.add(2, 21, "يَا أَيُّهَا النَّاسُ اعْبُدُوا رَبَّكُمُ")
    return Reciter("r", mushaf, times, lambda *a: np.full(4 * RATE, 0.1, np.float32))


TIMES = {(2, 21): [[0, 1, 0, 1000], [1, 2, 1000, 2000], [2, 3, 2000, 3000], [3, 4, 3000, 3900]]}


class Cuts(unittest.TestCase):
    def test_calling_ya_is_one_with_the_next_word(self):
        self.assertEqual(joined(["يا", "ايها", "الناس"], 2, 21), [0, 0, 1])

    def test_whole_ayah_keeps_the_whole_file(self):
        self.assertEqual(reciter({}).cuts("يا أيها الناس اعبدوا ربكم"), [(2, 21, None, None)])

    def test_part_of_an_ayah(self):
        self.assertEqual(reciter(TIMES).cuts("الناس اعبدوا"), [(2, 21, 1.0, 3.0)])

    def test_opening_part_starts_with_the_file(self):
        self.assertEqual(reciter(TIMES).cuts("يا أيها الناس"), [(2, 21, None, 2.0)])

    def test_basmala_is_not_in_the_reciters_file(self):
        self.assertEqual(reciter({}).cuts("الم"), [(2, 1, None, None)])

    def test_unknown_words_and_missing_times_are_refused(self):
        for r, quote in ((reciter(TIMES), "كلام آخر"), (reciter({}), "الناس اعبدوا")):
            with self.assertRaises(NoRecitation):
                r.cuts(quote)

    def test_wave_is_about_as_long_as_the_words(self):
        self.assertAlmostEqual(len(reciter(TIMES)("الناس اعبدوا")) / RATE, 2.0, delta=0.3)


if __name__ == "__main__":
    unittest.main()
