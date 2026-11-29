"""The book file as page images and a first machine reading."""
import hashlib
import subprocess
import tempfile
from pathlib import Path

WIDE = 1.15  # a scan wider than this times its height holds two pages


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
                part.save(out / f"{count:03d}.png")
    return count


def read(images: Path, out: Path, lang: str = "ara") -> None:
    """Machine reading of every page that has none yet."""
    Path(out).mkdir(parents=True, exist_ok=True)
    for image in sorted(Path(images).glob("*.png")):
        target = Path(out) / image.stem
        if not target.with_suffix(".txt").exists():
            subprocess.run(["tesseract", str(image), str(target), "-l", lang], check=True, capture_output=True)
