import unittest

from bookpod.chapters import parse
from bookpod.store import STAGES, Book
from tests.helpers import new_book


class Resume(unittest.TestCase):
    def test_resume_skips_done_pages(self):
        book = new_book()
        book.mark_page(1, "نص")
        book.mark_page(2, "نص")
        self.assertEqual(Book.open(book.root, book.slug).next_batch(), [3, 4])

    def test_page_file_without_status_is_redone(self):
        book = new_book()
        (book.dir / "pages" / "003.md").write_text("نصف صفحة", encoding="utf-8")
        self.assertIn(3, book.next_batch())

    def test_blank_page_counts_as_done(self):
        book = new_book()
        book.mark_page(1, "")
        self.assertNotIn(1, book.next_batch())

    def test_batch_size(self):
        self.assertEqual(new_book(pages=120).next_batch(size=50), list(range(1, 51)))

    def test_redoing_a_page_replaces_its_drops(self):
        book = new_book()
        book.mark_page(1, "نص", drops=[{"reason": "header", "text": "رأس"}])
        book.mark_page(1, "نص", drops=[{"reason": "figure", "text": "شكل"}])
        self.assertEqual([d["reason"] for d in book.drops(1)], ["figure"])

    def test_page_outside_the_book_is_refused(self):
        with self.assertRaises(ValueError):
            new_book(pages=4).mark_page(5, "نص")


class SameFile(unittest.TestCase):
    def test_same_file_returns_same_book(self):
        book = new_book()
        self.assertEqual(Book.for_file(book.root, book.sha).slug, book.slug)

    def test_other_file_returns_none(self):
        self.assertIsNone(Book.for_file(new_book().root, "b" * 64))

    def test_existing_slug_is_not_overwritten(self):
        book = new_book()
        with self.assertRaises(FileExistsError):
            Book.create(book.root, "kitab", "آخر", "آخر", "c" * 64, 9)


class Stages(unittest.TestCase):
    def test_new_book_starts_at_received(self):
        self.assertEqual(new_book().stage, "received")

    def test_stage_survives_reopening(self):
        book = new_book()
        book.advance("ocr")
        self.assertEqual(Book.open(book.root, book.slug).stage, "ocr")

    def test_stages_cannot_be_skipped(self):
        with self.assertRaises(ValueError):
            new_book().advance("spoken")

    def test_stage_names(self):
        self.assertEqual(
            STAGES,
            ["received", "ocr", "corrected", "reviewed", "spoken", "tashkeel", "episodes", "voiced"],
        )


class Chapters(unittest.TestCase):
    def test_headings_and_paragraphs(self):
        chapters = parse(
            ["@@ الفصل الأول\n\nفقرة أولى.\n\n@ عنوان فرعي\n\nفقرة ثانية.", "@@ الفصل الثاني\n\nفقرة."], "كتاب"
        )
        self.assertEqual([c.title for c in chapters], ["الفصل الأول", "الفصل الثاني"])
        self.assertEqual(
            [(p.text, p.subhead) for p in chapters[0].paragraphs],
            [("فقرة أولى.", False), ("عنوان فرعي", True), ("فقرة ثانية.", False)],
        )

    def test_paragraph_across_pages_joined_once(self):
        chapters = parse(["@@ فصل\n\nفقرة تبدأ هنا", "~ وتكتمل في الصفحة التالية.\n\nأخرى."], "كتاب")
        self.assertEqual(
            [p.text for p in chapters[0].paragraphs], ["فقرة تبدأ هنا وتكتمل في الصفحة التالية.", "أخرى."]
        )

    def test_blank_page_between_the_two_halves(self):
        chapters = parse(["@@ فصل\n\nأولها", "", "~ وآخرها."], "كتاب")
        self.assertEqual([p.text for p in chapters[0].paragraphs], ["أولها وآخرها."])

    def test_text_before_the_first_heading_is_kept(self):
        chapters = parse(["مقدمة بلا عنوان.", "@@ الفصل الأول\n\nنص."], "كتاب")
        self.assertEqual([c.title for c in chapters], ["كتاب", "الفصل الأول"])

    def test_lines_of_one_paragraph_are_joined(self):
        chapters = parse(["@@ فصل\n\nسطر أول\nسطر ثان."], "كتاب")
        self.assertEqual(chapters[0].paragraphs[0].text, "سطر أول سطر ثان.")


if __name__ == "__main__":
    unittest.main()
