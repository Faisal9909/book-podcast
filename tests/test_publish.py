import contextlib
import http.server
import io
import threading
import unittest

from bookpod import feed
from bookpod.__main__ import main
from bookpod.checks import gate
from bookpod.probe import broken
from bookpod.store import write_json
from tests.helpers import new_book


def run_main(book, *args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = main(["--data", str(book.root), *args])
    return code, out.getvalue()


class Voiced(unittest.TestCase):
    def book(self, done):
        book = new_book()
        for n in (1, 2):
            write_json(book.dir / "episodes" / f"ep{n:03d}.json", {"n": n, "title": "ح", "paragraphs": []})
        write_json(book.dir / "published.json", [book.audio_name(n) for n in done])
        return book

    def test_every_episode_published(self):
        self.assertEqual(gate(self.book([1, 2]), "voiced"), [])

    def test_missing_episode(self):
        self.assertEqual(len(gate(self.book([1]), "voiced")), 1)


class Commands(unittest.TestCase):
    def test_link(self):
        book = new_book()
        code, out = run_main(book, "link", book.slug)
        address = f"{feed.token(book.root)}/kitab.xml"
        self.assertEqual(code, 0)
        self.assertIn("https://faisal9909.github.io/book-podcast/" + address, out)

    def test_voice_waits_for_the_episodes_stage(self):
        book = new_book()
        code, out = run_main(book, "voice", book.slug)
        self.assertEqual(code, 1)
        self.assertIn("episodes", out)


class Server(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def answer(self, body):
        if "missing" in self.path:
            self.send_response(404)
            self.end_headers()
            return
        ranged = "Range" in self.headers and "norange" not in self.path
        self.send_response(206 if ranged else 200)
        self.end_headers()
        if body:
            self.wfile.write(b"x" * 100)

    def do_HEAD(self):
        self.answer(False)

    def do_GET(self):
        self.answer(True)


class Probe(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def test_good_address(self):
        self.assertEqual(broken([self.base + "/a.mp3"], wait=0), [])

    def test_missing_address(self):
        self.assertEqual(broken([self.base + "/a.mp3", self.base + "/missing.mp3"], wait=0), [1])

    def test_address_without_ranges(self):
        self.assertEqual(broken([self.base + "/norange.mp3"], wait=0), [0])


if __name__ == "__main__":
    unittest.main()
