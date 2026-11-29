"""Faults found by the final review; each test failed before its fix."""
import contextlib
import io
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from bookpod import feed, quran, review
from bookpod.__main__ import main
from bookpod.chapters import parse
from bookpod.checks import gate
from bookpod.numbers import value
from bookpod.spokencheck import differs
from bookpod.store import Book, write_json, write_text
from bookpod.todo import missing
from tests.helpers import new_book

LINES = [
    "1|1|بِسْمِ اللَّهِ الرَّحْمَٰنِ الرَّحِيمِ",
    "1|2|الْحَمْدُ لِلَّهِ رَبِّ الْعَالَمِينَ",
    "2|173|فَلَا إِثْمَ عَلَيْهِ إِنَّ اللَّهَ غَفُورٌ رَحِيمٌ",
    "5|34|فَاعْلَمُوا أَنَّ اللَّهَ غَفُورٌ رَحِيمٌ",
    "21|37|خُلِقَ الْإِنسَانُ مِنْ عَجَلٍ",
    "96|2|خَلَقَ الْإِنسَانَ مِنْ عَلَقٍ",
    "2|2|ذَٰلِكَ الْكِتَابُ لَا رَيْبَ فِيهِ هُدًى لِلْمُتَّقِينَ",
]


def mushaf():
    f = Path(tempfile.mkdtemp()) / "q.txt"
    f.write_text("\n".join(LINES), encoding="utf-8")
    return quran.load(f)


M = mushaf()


def page_book(text, ocr=None, **kw):
    book = new_book(pages=1)
    write_text(book.dir / "ocr" / "001.txt", text if ocr is None else ocr)
    book.mark_page(1, text, **kw)
    return book


def found(book, stage):
    return [p.message for p in gate(book, stage, M)]


def chapter_book(source, spoken, tashkeel=None):
    book = page_book("@@ فصل\n\n" + source)
    write_text(book.dir / "spoken" / "ch001.md", "@@ فصل\n" + spoken)
    if tashkeel is not None:
        write_text(book.dir / "tashkeel" / "ch001.md", tashkeel)
    return book


class VerseMatching(unittest.TestCase):
    def test_hamza_below_is_not_hamza_above(self):
        self.assertEqual(M.find("أن الله غفور رحيم"), [(5, 34)])
        self.assertEqual(M.find("إن الله غفور رحيم"), [(2, 173)])

    def test_bare_alef_matches_both(self):
        self.assertEqual(len(M.candidates("ان الله غفور رحيم")), 2)

    def test_any_true_occurrence_is_accepted_when_letters_agree(self):
        source = "قال ﴿خلق الإنسان من﴾ تعالى"
        for verse in ("خُلِقَ الْإِنسَانُ مِنْ", "خَلَقَ الْإِنسَانَ مِنْ"):
            self.assertEqual(found(chapter_book(source, f"قال ﴿{verse}﴾ تعالى"), "spoken"), [], verse)

    def test_invented_vowels_are_not_an_occurrence(self):
        self.assertTrue(found(chapter_book("قال ﴿خلق الإنسان من﴾", "قال ﴿خَلَقَ الْإِنسَانِ مِنْ﴾"), "spoken"))

    def test_ellipsis_inside_a_verse(self):
        book = page_book("قال ﴿ذلك الكتاب … هدى للمتقين﴾")
        self.assertEqual(found(book, "corrected"), [])

    def test_printed_form_that_differs_passes_only_when_tied_to_a_true_verse(self):
        book = page_book("قال ﴿ذلك الكتب لا ريب فيه﴾")
        self.assertEqual(len(found(book, "corrected")), 1)
        write_json(book.dir / "verses.json", [{"text": "ذلك الكتب لا ريب فيه", "mushaf": "ذلك الكتاب لا ريب فيه"}])
        self.assertEqual(found(book, "corrected"), [])
        write_json(book.dir / "verses.json", [{"text": "ذلك الكتب لا ريب فيه", "mushaf": "الحمد لله رب العالمين"}])
        self.assertEqual(len(found(book, "corrected")), 1)


class MarkOrder(unittest.TestCase):
    """Shadda and its vowel may be stored in either order; they look and sound the same."""

    SHADDA_FIRST = "رَب" + chr(0x651) + chr(0x650)
    VOWEL_FIRST = "رَب" + chr(0x650) + chr(0x651)

    def test_two_orders_are_one_verse(self):
        self.assertTrue(quran.same_vowels(self.SHADDA_FIRST, self.VOWEL_FIRST))

    def test_other_vowel_is_not(self):
        self.assertFalse(quran.same_vowels(self.SHADDA_FIRST, "رَب" + chr(0x651) + chr(0x64E)))

    def test_tashkeel_gate_accepts_both(self):
        book = chapter_book("قال", "قال ﴿" + self.SHADDA_FIRST + "﴾", "@@ فَصْل\nقَالَ ﴿" + self.VOWEL_FIRST + "﴾")
        self.assertEqual(found(book, "tashkeel"), [])


class VerseBrackets(unittest.TestCase):
    def test_unclosed_or_swapped_brackets(self):
        for text in ("قال ﴿الحمد لله رب الناس", "قال ﴾الحمد لله﴿", "قال ﴿الحمد ﴿لله﴾"):
            self.assertTrue(found(page_book(text), "corrected"), text)

    def test_spoken_cannot_drop_the_brackets(self):
        self.assertTrue(found(chapter_book("قال ﴿الحمد لله رب العالمين﴾", "قال الحمد لله رب العالمين"), "spoken"))

    def test_verse_outside_brackets_is_noticed(self):
        self.assertTrue(found(page_book("قال ذلك الكتاب لا ريب فيه هدى ثم سكت"), "corrected"))

    def test_basmala_in_passing_is_not(self):
        self.assertEqual(found(page_book("بسم الله الرحمن الرحيم وبعد"), "corrected"), [])


LINE = "هذا نص الصفحة كما كتبه المؤلف رحمه الله تعالى في كتابه"


class DropReasons(unittest.TestCase):
    QUESTION = " ".join(f"سؤال{n} ما المراد بهذا القول عند أهل العلم في هذا الباب" for n in range(10))

    def test_long_reason_does_not_excuse_another_sentence(self):
        other = "وهذا القول باطل لا يصح عند أحد"
        book = page_book(LINE, ocr=f"{LINE} {other} {self.QUESTION}", drops=[{"reason": "question", "text": self.QUESTION}])
        self.assertTrue(found(book, "corrected"))

    def test_reason_is_used_once(self):
        gone = "جملة طويلة تكررت في آخر هذه الصفحة"
        book = page_book(f"{LINE} وسط", ocr=f"{gone} {LINE} وسط {gone}", drops=[{"reason": "figure", "text": gone}])
        self.assertEqual(len(found(book, "corrected")), 1)

    def test_moved_text_needs_no_reason(self):
        a = "العمود الأيمن فيه كلام طويل عن المسألة الأولى وأدلتها"
        b = "العمود الأيسر فيه كلام آخر عن المسألة الثانية وفروعها"
        self.assertEqual(found(page_book(f"{a} {b}", ocr=f"{b} {a}"), "corrected"), [])

    def test_unreadable_machine_text_has_its_own_reason(self):
        text = "هذه فقرة واضحة في الصورة يقرؤها كل أحد"
        ocr = "قققف غغع ضضص ثثق ححخ ججد ذذر ززس"
        self.assertTrue(found(page_book(text, ocr=ocr), "corrected"))
        self.assertEqual(found(page_book(text, ocr=ocr, drops=[{"reason": "garbled", "text": text}]), "corrected"), [])

    def test_lost_negation_is_noticed(self):
        self.assertTrue(found(page_book("هذا يجوز عند الجمهور", ocr="هذا لا يجوز عند الجمهور"), "corrected"))

    def test_front_matter_has_a_reason(self):
        ocr = "فهرس الموضوعات المقدمة الفصل الأول الفصل الثاني الخاتمة"
        self.assertEqual(found(page_book("", ocr=ocr, drops=[{"reason": "matter", "text": ocr}]), "corrected"), [])


class SpokenNumbers(unittest.TestCase):
    def test_values(self):
        for text, want in (("خمسمئة وخمس", 505), ("ألف وتسعمئة وثمانية وأربعين", 1948), ("اثنتي عشرة", 12),
                           ("ثلاث مئة", 300), ("بخمسة", 5), ("العشرين", 20), ("الحادي عشر", 11), ("أولا", 1)):
            from bookpod.compare import unify
            self.assertEqual(value([unify(w) for w in text.split()]), want, text)

    def test_honest_readings_pass(self):
        for source, spoken in (
            ("توفي سنة 505 هـ رحمه الله", "توفي سنة خمسمئة وخمس للهجرة رحمه الله"),
            ("في سنة 1948 م وقع", "في سنة ألف وتسعمئة وثمانية وأربعين ميلادية وقع"),
            ("انظر ج 2 ص 15 منه", "انظر الجزء الثاني الصفحة الخامسة عشرة منه"),
            ("قدره بـ 5 دراهم", "قدره بخمسة دراهم"),
            ("في القرن الـ 20 ظهر", "في القرن العشرين ظهر"),
            ("القولان 1 و 2 ضعيفان", "القولان الأول والثاني ضعيفان"),
            ("عن عمر ﵁ قال", "عن عمر رضي الله عنه قال"),
            ("نحو 5% منهم", "نحو خمسة في المئة منهم"),
            ("قال ذلك(1) ثم مضى", "قال ذلك ثم مضى"),
            ("مفهوم Ego عنده", "مفهوم الإيجو عنده"),
        ):
            self.assertEqual(differs(source, spoken), [], spoken)

    def test_wrong_number(self):
        self.assertTrue(differs("سنة 505 في", "سنة تسعمئة وستين في"))

    def test_invention_beside_a_number(self):
        extra = " ".join(["كلام"] * 25)
        self.assertTrue(differs("سنة 505 في", f"سنة خمسمئة وخمس {extra} في"))
        self.assertTrue(differs("قال ذلك(1) ثم", f"قال ذلك {extra} ثم"))

    def test_number_cannot_vanish(self):
        self.assertTrue(differs("توفي سنة 505 رحمه الله", "توفي سنة رحمه الله"))

    def test_recorded_exception(self):
        book = chapter_book("نحو 2.5 منه", "نحو اثنين ونصف منه")
        self.assertTrue(found(book, "spoken"))
        write_json(book.dir / "spoken" / "ch001.ok.json", [{"source": "2 5", "spoken": "اثنين ونصف"}])
        self.assertEqual(found(book, "spoken"), [])


class Structure(unittest.TestCase):
    def test_heading_without_a_blank_line(self):
        chapter = parse(["@@ عنوان\nفقرة كاملة تبدأ هنا."], "كتاب")[0]
        self.assertEqual((chapter.title, [p.text for p in chapter.paragraphs]), ("عنوان", ["فقرة كاملة تبدأ هنا."]))

    def test_spoken_lines_follow_the_paragraphs(self):
        self.assertTrue(found(chapter_book("فقرة أولى\n\nفقرة ثانية", "فقرة أولى فقرة ثانية"), "spoken"))

    def test_tashkeel_keeps_the_lines(self):
        book = chapter_book("قال\n\nثم", "قال\nثم", "@@ فَصْل\nقَالَ ثُمَّ")
        self.assertTrue(found(book, "tashkeel"))

    def test_places_are_named(self):
        book = chapter_book("أولى هنا\n\nثانية هنا", "أولى هنا\nثالثة هنا")
        self.assertIn("سطر 3", gate(book, "spoken", M)[0].where)

    def test_taa_and_haa_are_two_words(self):
        book = new_book(pages=20)
        for n in range(1, 21):
            text = "فكرة" if n <= 10 else "فكره"
            write_text(book.dir / "ocr" / f"{n:03d}.txt", text)
            book.mark_page(n, text)
        self.assertEqual(found(book, "corrected"), [])


class FreshClone(unittest.TestCase):
    def test_saving_works_without_the_empty_folders(self):
        book = new_book(pages=1)
        for name in ("pages", "edits", "spoken", "tashkeel", "episodes"):
            shutil.rmtree(book.dir / name)
        Book.open(book.root, book.slug).mark_page(1, "نص")
        self.assertEqual(book.page(1), "نص")


class ReviewIdentity(unittest.TestCase):
    def test_decision_does_not_move_to_another_word(self):
        book = page_book("مضى ⟦زيد⟧ إلى ⟦بغداد⟧")
        first = next(d for d in review.next_items(book) if d.word == "زيد")
        review.resolve(book, first.n, "زياد")
        book.mark_page(1, "مضى زيد إلى ⟦بغداد⟧")
        review.close(book)
        self.assertEqual(book.page(1), "مضى زيد إلى بغداد")

    def test_mark_added_later_is_seen(self):
        book = page_book("مضى ⟦زيد⟧ إلى بغداد")
        review.close(book)
        book.mark_page(1, "مضى زيد إلى ⟦بغداد⟧")
        self.assertEqual([d.word for d in review.next_items(book)], ["بغداد"])
        review.close(book)
        self.assertEqual(book.page(1), "مضى زيد إلى بغداد")

    def test_three_batches_even_when_answers_are_partial(self):
        book = new_book(pages=50)
        for n in range(1, 51):
            book.mark_page(n, f"قبل ⟦كلمة{n}⟧ بعد")
        batches = 0
        while items := review.next_items(book):
            batches += 1
            for d in items[:-1]:
                review.resolve(book, d.n, "كما هي")
        self.assertEqual(batches, 3)

    def test_unanswered_batch_is_shown_again(self):
        book = page_book("مضى ⟦زيد⟧ إلى ⟦بغداد⟧")
        self.assertEqual([d.n for d in review.next_items(book)], [d.n for d in review.next_items(book)])

    def test_unclosed_mark_is_noticed(self):
        self.assertTrue(found(page_book("مضى ⟦زيد إلى بغداد"), "reviewed"))

    def test_number_zero_is_refused(self):
        with self.assertRaises(ValueError):
            review.resolve(page_book("⟦زيد⟧"), 0, "زياد")


def run_main(book, *args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = main(["--data", str(book.root), *args])
    return code, out.getvalue()


class Commands(unittest.TestCase):
    def test_earlier_gates_run_again(self):
        book = page_book(LINE)
        for stage in ("ocr", "corrected", "reviewed"):
            book.advance(stage)
        book.mark_page(1, "")
        code, out = run_main(book, "check", book.slug)
        self.assertEqual(code, 1)
        self.assertIn("corrected", out)

    def test_received_book_is_not_taken_as_read(self):
        book = new_book(pages=2)
        write_text(book.dir / "ocr" / "001.txt", "نص")
        self.assertEqual(run_main(book, "check", book.slug)[0], 1)
        write_text(book.dir / "ocr" / "002.txt", "")
        self.assertEqual(run_main(book, "check", book.slug)[0], 0)

    def test_chapters_are_listed_and_printed(self):
        book = new_book(pages=2)
        book.mark_page(1, "@@ الأول\n\nفقرة")
        book.mark_page(2, "@@ الثاني\n\n@ فرعي\n\nأخرى")
        self.assertIn("2. الثاني", run_main(book, "chapters", book.slug)[1])
        self.assertEqual(run_main(book, "chapter", book.slug, "2")[1], "@@ الثاني\n@ فرعي\nأخرى\n")

    def test_edits_are_recorded(self):
        book = new_book(pages=1)
        write_text(book.dir / "ocr" / "001.txt", "قال المولف هذا")
        f = Path(tempfile.mkdtemp()) / "b.json"
        f.write_text(json.dumps([{"page": 1, "text": "قال المؤلف هذا"}]), encoding="utf-8")
        run_main(book, "save", book.slug, str(f))
        edits = json.loads((book.dir / "edits" / "001.json").read_text(encoding="utf-8"))
        self.assertEqual(edits, [["المولف", "المؤلف"]])

    def test_status_shows_what_no_machine_verified(self):
        book = page_book(LINE, ocr="", drops=[{"reason": "unread", "text": LINE}], notes="حاشية قصيرة")
        out = run_main(book, "status", book.slug)[1]
        self.assertIn("بلا تحقق آلي: 11", out)
        self.assertIn("الحواشي: 2", out)

    def test_voice_refuses_unpushed_data(self):
        book = page_book(LINE)
        for stage in ("ocr", "corrected", "reviewed", "spoken", "tashkeel", "episodes"):
            book.advance(stage)
        subprocess.run(["git", "init", "-q", str(book.root)], check=True)
        code, out = run_main(book, "voice", book.slug)
        self.assertEqual(code, 1)
        self.assertIn("لم تُدفع", out)

    def test_source_is_kept(self):
        book = Book.create(Path(tempfile.mkdtemp()), "k", "ك", "م", "a" * 64, 1, source="drive:x")
        self.assertEqual(Book.open(book.root, "k").source, "drive:x")

    def test_bad_slug_is_refused(self):
        with self.assertRaises(ValueError):
            Book.create(Path(tempfile.mkdtemp()), "كتاب", "ك", "م", "a" * 64, 1)


class Audio(unittest.TestCase):
    def book(self, text="نص"):
        book = new_book()
        write_json(book.dir / "episodes" / "ep001.json", {"n": 1, "title": "ح", "paragraphs": [text]})
        return book

    def test_changed_text_is_recorded_again(self):
        book = self.book()
        name = book.audio_name(1)
        self.assertEqual(missing(book, "all", [name]), [])
        write_json(book.dir / "episodes" / "ep001.json", {"n": 1, "title": "ح", "paragraphs": ["نص آخر"]})
        self.assertEqual(missing(book, "all", [name]), [1])

    def test_old_recording_is_not_published_or_counted(self):
        book = self.book()
        audio = Path(tempfile.mkdtemp())
        (audio / book.audio_name(1)).write_bytes(b"\0" * 10)
        write_json(book.dir / "published.json", [book.audio_name(1)])
        self.assertEqual(gate(book, "voiced"), [])
        write_json(book.dir / "episodes" / "ep001.json", {"n": 1, "title": "ح", "paragraphs": ["نص آخر"]})
        self.assertEqual(len(gate(book, "voiced")), 1)
        self.assertEqual(feed.recorded(book, audio), [])

    def test_more_than_99_episodes_stay_in_order(self):
        book = new_book()
        for n in range(1, 121):
            write_json(book.dir / "episodes" / f"ep{n:03d}.json", {"n": n, "title": "ح", "paragraphs": [str(n)]})
        self.assertEqual(missing(book, "all", []), list(range(1, 121)))

    def test_publishing_never_makes_a_new_secret(self):
        with self.assertRaises(SystemExit):
            feed.read_token(Path(tempfile.mkdtemp()))


if __name__ == "__main__":
    unittest.main()
