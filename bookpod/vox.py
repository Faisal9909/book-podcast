"""Record one episode with VoxCPM2 in the narrator's voice, its verses from a reciter:

python -m bookpod.vox DATA SLUG N PARTS OUT.wav

The narrator is a sample the model made itself, kept with its words in the books branch; giving it to
every request keeps one voice through the book. The model can add or drop words, so everything is
heard back, and said again from another seed until it agrees with the text. Prints no book text.
"""
import json
import sys
import zlib
from pathlib import Path

import numpy as np

from .listen import whisper
from .narrate import NotRight, record
from .quran import load
from .reciter import open_reciter
from .store import Book, read_json
from .voice import RATE

SIZE = 260  # letters in a request, about half a minute
TRIES = 6
TINY = 25


def seeds(text: str):
    seed = zlib.crc32(text.encode())
    while True:
        yield seed % 2**31
        seed += 7919


def voxcpm(name: str, sample: Path, style: str = ""):
    """style: how to read, in English. The model follows it only without the sample's words."""
    import soxr
    import torch
    from voxcpm import VoxCPM

    model = VoxCPM.from_pretrained(name, load_denoiser=False)
    words = sample.with_suffix(".txt").read_text(encoding="utf-8").strip()
    turns = {}

    def say(text: str) -> np.ndarray:
        torch.manual_seed(next(turns.setdefault(text, seeds(text))))
        text = " ".join(text.split())
        how = {"text": f"({style}){text}"} if style else {"text": text, "prompt_wav_path": str(sample), "prompt_text": words}
        wave = model.generate(**how, reference_wav_path=str(sample), cfg_value=2.0, inference_timesteps=10)
        wave = np.asarray(wave, np.float32).squeeze()
        return soxr.resample(wave, model.tts_model.sample_rate, RATE)

    return say


def main(argv: list[str]) -> int:
    import soundfile

    data, slug, n, parts, out = argv
    here = Path(__file__).resolve().parent.parent
    config = json.loads((here / "config.json").read_text(encoding="utf-8"))["voxcpm"]
    book = Book.open(Path(data), slug)
    recite = open_reciter(config["reciter"], load(here / "data/quran-simple.txt"), Path(parts) / "quran")
    style = read_json(book.dir / "book.json", {}).get("style", "")
    say, hear, count = voxcpm(config["model"], Path(data) / config["sample"], style), whisper(), [0, 0.0]

    def counted(text: str) -> np.ndarray:
        wave = say(text)
        count[0], count[1] = count[0] + 1, count[1] + len(wave) / RATE
        print(f"reading {count[0]}: {len(wave) / RATE:.1f} s", flush=True)
        return wave

    try:
        wave = record(read_json(book.episode_file(int(n)), {})["paragraphs"], counted, hear, recite,
                      Path(parts) / "said", config["model"] + style, SIZE, TRIES, TINY, apart=True)
    except NotRight as exc:
        print(f"episode {n} was left out: {exc}", flush=True)
        return 1
    soundfile.write(out, wave, RATE)
    print(f"episode {n}: {len(wave) / RATE / 60:.1f} minutes from {count[0]} readings, {count[1] / 60:.1f} minutes said",
          flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
