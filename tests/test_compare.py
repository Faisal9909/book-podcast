import unittest

from bookpod.compare import long_runs, spelling_variants
from bookpod.textnorm import strip_diacritics, words


class TextNorm(unittest.TestCase):
    def test_strip_keeps_letters(self):
        self.assertEqual(strip_diacritics("الْعِلْمُ هٰذَا"), "العلم هذا")

    def test_strip_removes_tatweel(self):
        self.assertEqual(strip_diacritics("العـــلم"), "العلم")

    def test_words_drop_punctuation_and_keep_numbers(self):
        self.assertEqual(words("قال: «العِلم» (12) ﷺ"), ["قال", "العلم", "12", "ﷺ"])


class LongRuns(unittest.TestCase):
    def test_dropped_paragraph_is_reported(self):
        ocr = "أول الكلام هنا ثم فقرة كاملة سقطت من النص تماما وبعدها آخر الكلام"
        runs = long_runs(ocr, "أول الكلام هنا ثم وبعدها آخر الكلام", page=7)
        self.assertEqual([(r.kind, r.page) for r in runs], [("dropped", 7)])
        self.assertEqual(runs[0].words, ["فقرة", "كاملة", "سقطت", "من", "النص", "تماما"])

    def test_invented_sentence_is_reported(self):
        runs = long_runs("بداية ونهاية", "بداية جملة زادها النموذج من عنده هنا ونهاية", page=1)
        self.assertEqual([r.kind for r in runs], ["added"])

    def test_word_fix_is_not_reported(self):
        self.assertEqual(long_runs("قال المولف في كتابه", "قال المؤلف في كتابه", page=1), [])

    def test_long_replacement_is_both_dropped_and_added(self):
        ocr = "بداية أ1 ب2 ج3 د4 ه5 و6 نهاية"
        runs = long_runs(ocr, "بداية واحد اثنان ثلاثة أربعة خمسة ستة نهاية", page=3)
        self.assertEqual([r.kind for r in runs], ["dropped", "added"])

    def test_garbled_ocr_of_the_same_words_is_not_reported(self):
        ocr = "بدایه المولف کتاه الاحلاق الفاصله عند العربت القدیمه نهاية"
        runs = long_runs(ocr, "بداية المؤلف كتابه الأخلاق الفاضلة عند العرب القديمة نهاية", page=2)
        self.assertEqual(runs, [])

    def test_empty_page_has_no_runs(self):
        self.assertEqual(long_runs("", "", page=1), [])


class Spelling(unittest.TestCase):
    def test_two_spellings_found(self):
        got = spelling_variants({"01": "فى البيت فى الدار فى السوق", "02": "في البيت في الدار في السوق"})
        self.assertEqual(got["في"], {"فى": 3, "في": 3})

    def test_two_real_words_not_reported(self):
        same = "على علي على علي على علي أن إن أن إن أن إن"
        self.assertEqual(spelling_variants({"01": same, "02": same}), {})

    def test_rare_difference_not_reported(self):
        self.assertEqual(spelling_variants({"01": "فى البيت", "02": "في البيت"}), {})


if __name__ == "__main__":
    unittest.main()
