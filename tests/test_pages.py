import hashlib
import shutil
import tempfile
import unittest
from pathlib import Path

from bookpod import pages

try:
    from PIL import Image

    Image.init()  # the PDF writer needs the JPEG plugin loaded
except ImportError:
    Image = None

TOOLS = Image is not None and shutil.which("pdftoppm")


class Fingerprint(unittest.TestCase):
    def test_sha256(self):
        f = Path(tempfile.mkdtemp()) / "x"
        f.write_bytes(b"book")
        self.assertEqual(pages.sha256(f), hashlib.sha256(b"book").hexdigest())


class Rendered(unittest.TestCase):
    def test_folder_without_the_mark_is_not_whole(self):
        out = Path(tempfile.mkdtemp())
        (out / "001.png").write_bytes(b"x")
        self.assertEqual(pages.rendered(out), 0)


@unittest.skipUnless(TOOLS, "needs poppler and pillow")
class Render(unittest.TestCase):
    def pdf(self, *sizes):
        f = Path(tempfile.mkdtemp()) / "b.pdf"
        images = [Image.new("L", s, 255) for s in sizes]
        images[0].save(f, save_all=True, append_images=images[1:])
        return f

    def test_one_image_per_page(self):
        out = Path(tempfile.mkdtemp())
        self.assertEqual(pages.render(self.pdf((300, 450), (300, 450)), out, dpi=72), 2)
        self.assertEqual(sorted(p.name for p in out.glob("*.png")), ["001.png", "002.png"])
        self.assertEqual(pages.rendered(out), 2)

    def test_wide_scan_becomes_two_pages_right_first(self):
        spread = Image.new("L", (600, 450), 255)
        spread.paste(0, (300, 0, 600, 450))  # right half black
        f = Path(tempfile.mkdtemp()) / "w.pdf"
        spread.save(f)
        out = Path(tempfile.mkdtemp())
        self.assertEqual(pages.render(f, out, dpi=72), 2)
        shades = [Image.open(out / n).convert("L").resize((1, 1)).getpixel((0, 0)) for n in ("001.png", "002.png")]
        self.assertLess(shades[0], shades[1])

    @unittest.skipUnless(shutil.which("tesseract"), "needs tesseract")
    def test_blank_page_reads_as_empty(self):
        images, out = Path(tempfile.mkdtemp()), Path(tempfile.mkdtemp())
        pages.render(self.pdf((300, 450)), images, dpi=72)
        self.assertEqual(pages.read(images, out, limit=0), 1)
        self.assertEqual(pages.read(images, out), 0)
        self.assertEqual((out / "001.txt").read_text(encoding="utf-8").strip(), "")


if __name__ == "__main__":
    unittest.main()
