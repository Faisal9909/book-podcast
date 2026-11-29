import unittest

from bookpod import review
from bookpod.store import Book
from tests.helpers import new_book


def book_with_doubts(count):
    book = new_book(pages=count)
    for n in range(1, count + 1):
        book.mark_page(n, f"كلام قبل ⟦كلمة{n}⟧ وكلام بعد")
    return book


class Review(unittest.TestCase):
    def test_review_caps(self):
        book, seen = book_with_doubts(50), 0
        while items := review.next_items(book):
            self.assertLessEqual(len(items), 10)
            for i in items:
                review.resolve(book, i.n, "كما هي")
            seen += len(items)
        self.assertEqual((seen, review.unreviewed(book)), (30, 20))

    def test_most_dangerous_first(self):
        book = new_book(pages=2)
        book.mark_page(1, "⟦عادية⟧ و ⟦زيد|علم⟧ و ⟦خبر|حديث⟧")
        book.mark_page(2, "⟦الرحيم|آية⟧")
        self.assertEqual([i.word for i in review.next_items(book)], ["الرحيم", "خبر", "زيد", "عادية"])

    def test_item_shows_page_and_context(self):
        item = review.next_items(book_with_doubts(1))[0]
        self.assertEqual((item.page, item.context), (1, "كلام قبل كلمة1 وكلام بعد"))

    def test_decisions_are_applied_on_close(self):
        book = new_book(pages=1)
        book.mark_page(1, "أول ⟦خطا⟧ ثم ⟦خطا⟧ آخر")
        review.resolve(book, review.next_items(book)[0].n, "خطأ")
        review.close(book)
        self.assertEqual(book.page(1), "أول خطأ ثم خطا آخر")
        self.assertEqual(review.unreviewed(book), 1)

    def test_decisions_survive_a_cut_session(self):
        book = book_with_doubts(12)
        for i in review.next_items(book):
            review.resolve(book, i.n, "كما هي")
        again = Book.open(book.root, book.slug)
        self.assertEqual(len(review.next_items(again)), 2)

    def test_closing_unseen_records_what_was_not_reviewed(self):
        book = book_with_doubts(3)
        review.close(book)
        self.assertEqual((review.next_items(book), review.unreviewed(book)), ([], 3))
        self.assertEqual(book.page(1), "كلام قبل كلمة1 وكلام بعد")


if __name__ == "__main__":
    unittest.main()
