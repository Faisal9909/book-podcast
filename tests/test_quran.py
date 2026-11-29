import unittest
from pathlib import Path

from bookpod import quran
from bookpod.textnorm import strip_diacritics

FATIHA = Path(__file__).with_name("fatiha.txt")


class Verses(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mushaf = quran.load(FATIHA)

    def test_fragment_found(self):
        self.assertIn((1, 2), self.mushaf.find("الحمد لله رب العالمين"))

    def test_altered_verse_not_found(self):
        self.assertEqual(self.mushaf.find("الحمد لله رب الناس اجمعين"), [])

    def test_vowelled_matches_letters(self):
        v = self.mushaf.vowelled("الحمد لله رب العالمين")
        self.assertEqual(strip_diacritics(v), "الحمد لله رب العالمين")
        self.assertNotEqual(v, strip_diacritics(v))

    def test_fragment_across_two_verses(self):
        self.assertEqual(self.mushaf.find("رب العالمين الرحمن الرحيم"), [(1, 2), (1, 3)])

    def test_verse_marks_and_numbers_are_ignored(self):
        self.assertEqual(self.mushaf.find("مالك يوم الدين ۝٤ إياك نعبد (٥)"), [(1, 4), (1, 5)])

    def test_book_spelling_of_hamza_is_accepted(self):
        self.assertEqual(self.mushaf.find("اياك نعبد"), [(1, 5)])

    def test_part_of_a_word_is_not_a_match(self):
        self.assertEqual(self.mushaf.find("حمد لله"), [])

    def test_unknown_fragment_has_no_vowelled_form(self):
        self.assertIsNone(self.mushaf.vowelled("ليس من القرآن"))

    def test_verses_in_text(self):
        self.assertEqual(quran.verses_in("قال ﴿الحمد لله﴾ ثم ﴿ مالك يوم الدين ﴾"), ["الحمد لله", "مالك يوم الدين"])


if __name__ == "__main__":
    unittest.main()
