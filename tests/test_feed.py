import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from bookpod import feed
from bookpod.store import read_json, write_json
from tests.helpers import new_book

ITUNES = "{http://www.itunes.com/dtds/podcast-1.0.dtd}"
BASE = "https://x/secret"
TEXT = "أول كلام الكتاب الذي لا يظهر"


def book_with_audio(sizes, slug="kitab"):
    """A book whose episode n has sizes[n-1] bytes of audio, and the folder holding it."""
    book = new_book(slug=slug, title="كتاب & مثال")
    audio = Path(tempfile.mkdtemp())
    for n, size in enumerate(sizes, 1):
        write_json(book.dir / "episodes" / f"ep{n:03d}.json", {"n": n, "title": f"فصل {n}", "paragraphs": [TEXT]})
        if size:
            (audio / book.audio_name(n)).write_bytes(b"\0" * size)
    return book, audio


def channel(book, audio):
    return ET.fromstring(feed.build_feed(book, audio, BASE)).find("channel")


class Feed(unittest.TestCase):
    def test_description_has_no_book_text(self):
        self.assertNotIn(TEXT, feed.build_feed(*book_with_audio([100]), BASE))

    def test_serial_order_lengths_and_numbers(self):
        ch = channel(*book_with_audio([100, 200]))
        self.assertEqual(ch.find(ITUNES + "type").text, "serial")
        self.assertEqual([i.find("enclosure").get("length") for i in ch.findall("item")], ["100", "200"])
        self.assertEqual([i.find(ITUNES + "episode").text for i in ch.findall("item")], ["1", "2"])

    def test_dates_follow_the_order(self):
        from email.utils import parsedate_to_datetime

        dates = [parsedate_to_datetime(i.find("pubDate").text) for i in channel(*book_with_audio([1, 1, 1])).findall("item")]
        self.assertEqual(dates, sorted(set(dates)))

    def test_attribution_present(self):
        self.assertIn("Fasih", channel(*book_with_audio([100])).find("description").text)

    def test_episode_without_audio_is_left_out(self):
        items = channel(*book_with_audio([100, 0, 300])).findall("item")
        self.assertEqual([i.find(ITUNES + "episode").text for i in items], ["1", "3"])

    def test_title_is_escaped(self):
        self.assertEqual(channel(*book_with_audio([1])).find("title").text, "كتاب & مثال")

    def test_audio_address(self):
        book, audio = book_with_audio([1])
        url = channel(book, audio).find("item/enclosure").get("url")
        self.assertEqual(url, f"{BASE}/kitab/{book.audio_name(1)}")

    def test_old_recording_stays_until_the_new_voice_reads_the_episode(self):
        book, audio = book_with_audio([8000, 8000])
        book.voice = "gemini"
        (audio / book.audio_name(1)).write_bytes(b"\0" * 16000)
        ch = channel(book, audio)
        self.assertEqual([i.find("enclosure").get("url").rsplit("/", 1)[1] for i in ch.findall("item")],
                         [book.audio_name(1), book.first_audio_name(2)])
        self.assertEqual([i.find(ITUNES + "duration").text for i in ch.findall("item")], ["2", "2"])
        self.assertIn("Gemini", ch.find("description").text)

    def test_channel_is_kept_out_of_directories(self):
        self.assertEqual(channel(*book_with_audio([1])).find(ITUNES + "block").text, "Yes")

    def test_duration_from_the_bitrate(self):
        self.assertEqual(channel(*book_with_audio([4000 * 90])).find("item/" + ITUNES + "duration").text, "90")


class Site(unittest.TestCase):
    def build(self, sizes, **kw):
        book, audio = book_with_audio(sizes)
        releases = Path(tempfile.mkdtemp())
        audio.rename(releases / book.slug)
        out = Path(tempfile.mkdtemp()) / "site"
        feed.build_site(book.root, releases, out, "tok", "https://x", cover=lambda title, f: f.write_bytes(b"png"), **kw)
        return book, out

    def test_layout(self):
        book, out = self.build([10, 20])
        names = sorted(str(p.relative_to(out)).replace("\\", "/") for p in out.rglob("*") if p.is_file())
        self.assertEqual(names, ["index.html", "robots.txt", "tok/kitab.xml", "tok/kitab/cover.png",
                                 f"tok/kitab/{book.audio_name(1)}", f"tok/kitab/{book.audio_name(2)}"])

    def test_front_page_does_not_show_the_secret(self):
        _, out = self.build([10])
        self.assertNotIn("tok", (out / "index.html").read_text(encoding="utf-8"))

    def test_published_list_is_written(self):
        book, _ = self.build([10, 0, 30])
        self.assertEqual(feed.published(book), [book.audio_name(1), book.audio_name(3)])

    def test_site_over_limit_stops(self):
        with self.assertRaises(SystemExit):
            self.build([600, 600], limit=1000)

    def test_book_without_audio_has_no_channel(self):
        _, out = self.build([0])
        self.assertFalse((out / "tok" / "kitab.xml").exists())

    def test_unlisted_book_has_no_channel(self):
        book, audio = book_with_audio([100])
        info = read_json(book.dir / "book.json", {})
        write_json(book.dir / "book.json", {**info, "unlisted": True})
        releases, out = Path(tempfile.mkdtemp()), Path(tempfile.mkdtemp()) / "site"
        audio.rename(releases / book.slug)
        feed.build_site(book.dir.parent.parent, releases, out, "secret", "https://x", cover=lambda title, f: None)
        self.assertFalse((out / "secret" / f"{book.slug}.xml").exists())
        self.assertFalse((out / "secret" / book.slug).exists())

    def test_own_cover_is_used_under_its_own_name(self):
        book, audio = book_with_audio([10])
        (book.dir / "cover.jpg").write_bytes(b"jpg")
        releases = Path(tempfile.mkdtemp())
        audio.rename(releases / book.slug)
        out = Path(tempfile.mkdtemp()) / "site"
        feed.build_site(book.root, releases, out, "tok", "https://x", cover=lambda title, f: self.fail("drawn"))
        name = feed.cover_name(book)
        self.assertRegex(name, r"^cover-[0-9a-f]{8}\.jpg$")
        self.assertEqual((out / "tok" / "kitab" / name).read_bytes(), b"jpg")
        self.assertIn(f"https://x/tok/kitab/{name}", (out / "tok" / "kitab.xml").read_text(encoding="utf-8"))

    def test_failed_cover_does_not_stop_the_book(self):
        book, audio = book_with_audio([10])
        releases = Path(tempfile.mkdtemp())
        audio.rename(releases / book.slug)
        out = Path(tempfile.mkdtemp()) / "site"

        def broken(title, f):
            raise RuntimeError("no Chrome")

        feed.build_site(book.root, releases, out, "tok", "https://x", cover=broken)
        self.assertTrue((out / "tok" / "kitab.xml").exists())


class Token(unittest.TestCase):
    def test_made_once(self):
        root = Path(tempfile.mkdtemp())
        first = feed.token(root)
        self.assertGreaterEqual(len(first), 24)
        self.assertEqual(feed.token(root), first)


if __name__ == "__main__":
    unittest.main()
