"""The book file as page images and a first machine reading."""
import hashlib
import subprocess
import tempfile
from pathlib import Path

from .store import write_text

WIDE = 1.15  # a scan wider than this times its height holds two pages


DONE = "rendered"  # written last, with the number of images
SIDE = 2400  # pixels; a longer side adds nothing a reader can use


def rendered(images: Path) -> int:
    f = Path(images) / DONE
    return int(f.read_text()) if f.exists() else 0


def sha256(path: Path) -> str:
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def render(pdf: Path, out: Path, dpi: int = 200) -> int:
    """001.png, 002.png, ... in reading order; returns how many."""
    from PIL import Image

    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    count = 0
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["pdftoppm", "-r", str(dpi), "-png", str(pdf), f"{tmp}/p"], check=True)
        # pdftoppm pads its numbers to one width, so names sort in page order
        for scan in sorted(Path(tmp).glob("p-*.png")):
            with Image.open(scan) as image:
                width, height = image.size
                if width > WIDE * height:
                    halves = [(width // 2, 0, width, height), (0, 0, width // 2, height)]
                    parts = [image.crop(box) for box in halves]
                else:
                    parts = [image.copy()]
            for part in parts:
                count += 1
                part.thumbnail((SIDE, SIDE))
                part.save(out / f"{count:03d}.png")
    (out / DONE).write_text(str(count))
    return count


def read(images: Path, out: Path, lang: str = "ara", limit: int | None = None) -> int:
    """Machine reading of pages that have none yet, at most `limit`; returns how many remain."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    left = [i for i in sorted(Path(images).glob("*.png")) if not (out / f"{i.stem}.txt").exists()]
    for image in left[:limit]:
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(["tesseract", str(image), f"{tmp}/t", "-l", lang], check=True, capture_output=True)
            write_text(out / f"{image.stem}.txt", Path(f"{tmp}/t.txt").read_text(encoding="utf-8"))
    return len(left) - len(left[:limit])
