import unittest

from bookpod.chapters import Chapter, Paragraph
from bookpod.episodes import split

WPM = 100


def chapter(minutes, subheads=(), title="فصل", step=1):
    """One paragraph of WPM words per minute; `subheads` are minutes a subheading starts at."""
    paragraphs = []
    for minute in range(0, minutes, step):
        if minute in subheads:
            paragraphs.append(Paragraph(f"عنوان{minute}", subhead=True))
        paragraphs.append(Paragraph(" ".join([f"ك{minute}"] * WPM * step)))
    return Chapter(title, paragraphs)


def lengths(episodes):
    return [round(e.minutes) for e in episodes]


class Split(unittest.TestCase):
    def test_long_chapter_splits_at_subheading(self):
        self.assertEqual(lengths(split([chapter(50, subheads=[20, 40])], WPM)), [20, 20, 10])

    def test_short_chapter_joins_next(self):
        self.assertEqual(len(split([chapter(3), chapter(20)], WPM)), 1)

    def test_short_last_chapter_joins_the_one_before(self):
        self.assertEqual(len(split([chapter(20), chapter(3)], WPM)), 1)

    def test_nothing_lost_or_repeated(self):
        chapters = [chapter(m, title=f"ف{m}") for m in (3, 20, 50, 8)]
        got = sum((e.paragraphs for e in split(chapters, WPM)), [])
        want = [p.text for c in chapters for p in c.paragraphs]
        self.assertEqual(got, want)

    def test_long_chapter_without_subheadings_splits_at_paragraphs(self):
        sizes = lengths(split([chapter(70)], WPM))
        self.assertTrue(all(15 <= s <= 30 for s in sizes), sizes)

    def test_one_huge_paragraph_stays_whole(self):
        self.assertEqual(lengths(split([chapter(45, step=45)], WPM)), [45])

    def test_titles_and_numbers(self):
        eps = split([chapter(20, title="الأول"), chapter(50, subheads=[25], title="الثاني")], WPM)
        self.assertEqual([(e.n, e.title) for e in eps], [(1, "الأول"), (2, "الثاني (1)"), (3, "الثاني (2)")])

    def test_joined_chapters_share_a_title(self):
        self.assertEqual(split([chapter(3, title="تمهيد"), chapter(20, title="الأول")], WPM)[0].title, "تمهيد، الأول")

    def test_no_chapters(self):
        self.assertEqual(split([], WPM), [])


if __name__ == "__main__":
    unittest.main()
