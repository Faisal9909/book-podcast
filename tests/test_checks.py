import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from bookpod import quran, review
from bookpod.__main__ import main
from bookpod.checks import gate
from bookpod.store import Book, write_json, write_text
from tests.helpers import new_book

MUSHAF = quran.load(Path(__file__).with_name("fatiha.txt"))
LINE = "هذا نص الصفحة كما كتبه المؤلف رحمه الله تعالى في كتابه"
EXTRA = "فقرة كاملة سقطت من النص تماما"


def with_ocr(book, n, text):
    write_text(book.dir / "ocr" / f"{n:03d}.txt", text)


def one_page(text, ocr=None, **kw):
    book = new_book(pages=1)
    with_ocr(book, 1, text if ocr is None else ocr)
    book.mark_page(1, text, **kw)
    return book


def messages(book, stage):
    return [p.message for p in gate(book, stage, MUSHAF)]


class Corrected(unittest.TestCase):
    def test_clean_page_passes(self):
        self.assertEqual(messages(one_page("@@ فصل\n\n" + LINE, ocr="فصل " + LINE), "corrected"), [])

    def test_missing_page(self):
        book = new_book(pages=2)
        with_ocr(book, 1, LINE)
        book.mark_page(1, LINE)
        self.assertEqual([p.where for p in gate(book, "corrected", MUSHAF)], ["صفحة 2"])

    def test_dropped_without_reason(self):
        self.assertEqual(len(messages(one_page(LINE, ocr=LINE + " " + EXTRA), "corrected")), 1)

    def test_dropped_with_reason_passes(self):
        book = one_page(LINE, ocr=LINE + " " + EXTRA, drops=[{"reason": "figure", "text": EXTRA}])
        self.assertEqual(messages(book, "corrected"), [])

    def test_reason_must_be_known(self):
        book = one_page(LINE, ocr=LINE + " " + EXTRA, drops=[{"reason": "boring", "text": EXTRA}])
        self.assertEqual(len(messages(book, "corrected")), 1)

    def test_reason_for_other_text_does_not_cover_it(self):
        book = one_page(LINE, ocr=LINE + " " + EXTRA, drops=[{"reason": "figure", "text": "رأس"}])
        self.assertEqual(len(messages(book, "corrected")), 1)

    def test_footnote_kept_in_notes_is_not_dropped(self):
        self.assertEqual(messages(one_page(LINE, ocr=LINE + " " + EXTRA, notes=EXTRA), "corrected"), [])

    def test_added_text_needs_a_reason(self):
        self.assertEqual(len(messages(one_page(LINE + " " + EXTRA, ocr=LINE), "corrected")), 1)

    def test_text_the_machine_missed_passes_when_recorded(self):
        book = one_page(LINE + " " + EXTRA, ocr=LINE, drops=[{"reason": "unread", "text": EXTRA}])
        self.assertEqual(messages(book, "corrected"), [])

    def test_blank_page_passes(self):
        self.assertEqual(messages(one_page(""), "corrected"), [])

    def test_two_spellings(self):
        book = new_book(pages=20)
        for n in range(1, 21):
            text = "فى البيت" if n <= 10 else "في البيت"
            with_ocr(book, n, text)
            book.mark_page(n, text)
        self.assertEqual(len(messages(book, "corrected")), 1)
        write_json(book.dir / "spelling.json", ["في"])
        self.assertEqual(messages(book, "corrected"), [])

    def test_altered_verse(self):
        self.assertEqual(len(messages(one_page("قال ﴿الحمد لله رب الناس﴾ تعالى"), "corrected")), 1)

    def test_true_verse_passes(self):
        self.assertEqual(messages(one_page("قال ﴿الحمد لله رب العالمين﴾ تعالى"), "corrected"), [])

    def test_verse_with_no_mushaf_file_is_a_problem(self):
        self.assertEqual(len(gate(one_page("قال ﴿الحمد لله﴾"), "corrected", None)), 1)

    def test_paragraph_across_pages_joined_once(self):
        book = new_book(pages=2)
        book.mark_page(1, "@@ فصل\n\nفقرة تبدأ هنا")
        book.mark_page(2, "~ وتكتمل في الصفحة التالية")
        self.assertEqual(book.chapter_text(1).count("فقرة تبدأ هنا وتكتمل في الصفحة التالية"), 1)


class Reviewed(unittest.TestCase):
    def test_marked_word_left(self):
        self.assertEqual(len(messages(one_page("كلمة ⟦مشكوكة⟧ هنا"), "reviewed")), 1)

    def test_closed_review_passes(self):
        book = one_page("كلمة ⟦مشكوكة⟧ هنا")
        review.close(book)
        self.assertEqual(messages(book, "reviewed"), [])


class Spoken(unittest.TestCase):
    def book(self, source, spoken):
        book = one_page("@@ فصل\n\n" + source)
        if spoken is not None:
            write_text(book.dir / "spoken" / "ch001.md", "@@ فصل\n" + spoken)
        return book

    def test_chapter_title_must_be_the_first_line(self):
        book = self.book("قال المؤلف", None)
        write_text(book.dir / "spoken" / "ch001.md", "قال المؤلف")
        self.assertEqual(len(messages(book, "spoken")), 1)

    def test_subheading_mark_is_not_a_word(self):
        self.assertTrue(self.ok("@ عنوان\n\nنص الفقرة", "@ عنوان\nنص الفقرة"))

    def ok(self, source, spoken):
        return messages(self.book(source, spoken), "spoken") == []

    def test_missing_file(self):
        self.assertFalse(self.ok("نص", None))

    def test_same_text_passes(self):
        self.assertTrue(self.ok("قال المؤلف رحمه الله", "قال المؤلف رحمه الله"))

    def test_number_becomes_words(self):
        self.assertTrue(self.ok("في سنة 12 من الهجرة (كذا)", "في سنة اثنتي عشرة من الهجرة، كذا"))

    def test_symbol_becomes_words(self):
        self.assertTrue(self.ok("قال النبي ﷺ ذلك", "قال النبي صلى الله عليه وسلم ذلك"))

    def test_left_over_marks(self):
        for left in ("في سنة 12", "في سنة ١٢", "قال (كذا)", "قال ﷺ", "قال Freud"):
            self.assertFalse(self.ok(left, left), left)

    def test_changed_word(self):
        self.assertFalse(self.ok("قال المؤلف رحمه الله", "قال الكاتب رحمه الله"))

    def test_word_changed_beside_a_number(self):
        self.assertFalse(self.ok("سنة 12 هجرية ثم مضى", "سنة اثنتي عشرة ميلادية ثم مضى"))

    def test_dropped_word(self):
        self.assertFalse(self.ok("قال المؤلف رحمه الله", "قال المؤلف الله"))

    def test_added_sentence(self):
        self.assertFalse(self.ok("قال المؤلف", "قال المؤلف وهو يبتسم"))

    def test_verse_must_be_the_mushaf_text(self):
        self.assertTrue(self.ok("قال ﴿الحمد لله رب العالمين﴾", "قال ﴿الْحَمْدُ لِلَّهِ رَبِّ الْعَالَمِينَ﴾"))
        self.assertFalse(self.ok("قال ﴿الحمد لله رب العالمين﴾", "قال ﴿الحمد لله رب العالمين﴾"))


class Tashkeel(unittest.TestCase):
    def ok(self, spoken, tashkeel):
        book = one_page("@@ فصل\n\n" + spoken)
        write_text(book.dir / "spoken" / "ch001.md", spoken)
        if tashkeel is not None:
            write_text(book.dir / "tashkeel" / "ch001.md", tashkeel)
        return messages(book, "tashkeel") == []

    def test_full(self):
        self.assertTrue(self.ok("قال المؤلف في كتابه.", "قَالَ الْمُؤَلِّفُ فِي كِتَابِهِ."))

    def test_missing_file(self):
        self.assertFalse(self.ok("قال", None))

    def test_changed_letter(self):
        self.assertFalse(self.ok("قال المؤلف", "قَالَ الْكَاتِبُ"))

    def test_bare_word(self):
        self.assertFalse(self.ok("قال المؤلف", "قَالَ المؤلف"))

    def test_short_bare_word_passes(self):
        self.assertTrue(self.ok("في كتابه", "في كِتَابِهِ"))

    def test_verse_marks_changed(self):
        verse = "﴿الْحَمْدُ لِلَّهِ﴾"
        self.assertTrue(self.ok("قال " + verse, "قَالَ " + verse))
        self.assertFalse(self.ok("قال " + verse, "قَالَ ﴿الْحَمْدَ لِلَّهِ﴾"))


class Episodes(unittest.TestCase):
    def ok(self, paragraphs):
        book = one_page("@@ فصل\n\nأ")
        write_text(book.dir / "tashkeel" / "ch001.md", "@@ أَوَّل\n@ ثَانِي\n\nثَالِث")
        for n, part in enumerate(paragraphs, 1):
            write_json(book.dir / "episodes" / f"ep{n:03d}.json", {"n": n, "title": "ح", "paragraphs": part})
        return messages(book, "episodes") == []

    def test_whole(self):
        self.assertTrue(self.ok([["أَوَّل", "ثَانِي"], ["ثَالِث"]]))

    def test_missing_paragraph(self):
        self.assertFalse(self.ok([["أَوَّل"], ["ثَالِث"]]))

    def test_repeated_paragraph(self):
        self.assertFalse(self.ok([["أَوَّل", "ثَانِي"], ["ثَانِي", "ثَالِث"]]))

    def test_no_episodes(self):
        self.assertFalse(self.ok([]))


class CommandLine(unittest.TestCase):
    def run_main(self, book, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main(["--data", str(book.root), *args])
        return code, out.getvalue()

    def test_check_prints_no_book_text(self):
        book = one_page(LINE, ocr=LINE + " " + EXTRA)
        book.advance("ocr")
        code, out = self.run_main(book, "check", book.slug)
        self.assertEqual(code, 1)
        self.assertNotIn("سقطت", out)
        self.assertIn("صفحة 1", out)
        self.assertEqual(Book.open(book.root, book.slug).stage, "ocr")

    def test_check_advances_when_clean(self):
        book = one_page(LINE)
        book.advance("ocr")
        self.assertEqual(self.run_main(book, "check", book.slug)[0], 0)
        self.assertEqual(Book.open(book.root, book.slug).stage, "corrected")

    def test_batch_lists_next_pages(self):
        book = new_book(pages=3)
        book.mark_page(1, "نص")
        self.assertEqual(self.run_main(book, "batch", book.slug)[1].split(), ["2", "3"])

    def test_save_stores_pages_from_a_file(self):
        book = new_book(pages=2)
        f = Path(tempfile.mkdtemp()) / "batch.json"
        f.write_text(json.dumps([{"page": 1, "text": "نص", "notes": "حاشية"}]), encoding="utf-8")
        self.run_main(book, "save", book.slug, str(f))
        self.assertEqual((book.page(1), book.notes(1), book.next_batch()), ("نص", "حاشية", [2]))

    def test_review_shows_items_and_decide_records(self):
        book = one_page("كلمة ⟦مشكوكة⟧ هنا")
        self.assertIn("1. صفحة 1", self.run_main(book, "review", book.slug)[1])
        self.run_main(book, "decide", book.slug, "1", "مشكوكةٌ")
        self.run_main(book, "review", book.slug, "--close")
        self.assertEqual(book.page(1), "كلمة مشكوكةٌ هنا")

    def test_episodes_command_covers_the_whole_book(self):
        book = one_page("@@ الأول\n\nفقرة أولى\n\n@ عنوان\n\nفقرة ثانية")
        write_text(book.dir / "spoken" / "ch001.md", "@@ الأول\nفقرة أولى\n@ عنوان\nفقرة ثانية")
        write_text(book.dir / "tashkeel" / "ch001.md", "@@ الْأَوَّل\nفِقْرَة أُولَى\n@ عُنْوَان\nفِقْرَة ثَانِيَة")
        for stage in ("ocr", "corrected", "reviewed", "spoken", "tashkeel"):
            book.advance(stage)
        self.run_main(book, "episodes", book.slug)
        self.assertEqual(self.run_main(book, "check", book.slug)[0], 0)
        first = json.loads((book.dir / "episodes" / "ep001.json").read_text(encoding="utf-8"))
        self.assertEqual((first["title"], first["paragraphs"][0]), ("الأول", "الْأَوَّل"))

    def test_episodes_command_replaces_older_ones(self):
        book = one_page("@@ الأول\n\nأ")
        write_text(book.dir / "tashkeel" / "ch001.md", "@@ الْأَوَّل\nفِقْرَة")
        write_json(book.dir / "episodes" / "ep009.json", {"n": 9, "title": "قديم", "paragraphs": []})
        self.run_main(book, "episodes", book.slug)
        self.assertEqual([f.name for f in sorted((book.dir / "episodes").glob("*.json"))], ["ep001.json"])

    def test_status_names_stage_and_remaining_pages(self):
        book = new_book(pages=3)
        out = self.run_main(book, "status", book.slug)[1]
        self.assertIn("received", out)
        self.assertIn("3", out)


if __name__ == "__main__":
    unittest.main()
