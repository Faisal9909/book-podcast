"""The quoted verses from a real recitation: the quoted words are cut out of the reciter's own ayah.

Recordings are everyayah.com's, one file per ayah. Word times are quran-align's (CC BY 4.0), counted
over Tanzil's Uthmani text, which joins the calling يا to the word after it.
"""
import io
import json
import subprocess
import urllib.request
import zipfile
from pathlib import Path

import numpy as np

from .quran import Mushaf, _tokens
from .voice import RATE

TIMES = "https://github.com/cpfair/quran-align/releases/download/release-2016-11-24/quran-align-data-2016-11-24.zip"
AYAH = "https://everyayah.com/data/{reciter}/{sura:03d}{aya:03d}.mp3"
BASMALA = ["بسم", "الله", "الرحمن", "الرحيم"]


class NoRecitation(RuntimeError):
    pass


def joined(plain: list[str], sura: int, aya: int) -> list[int | None]:
    """For each word of the simple text, its place in the timed text; None for an opening basmala
    the reciter's file leaves out."""
    places, at, i = [], 0, 0
    if aya == 1 and sura not in (1, 9) and plain[:4] == BASMALA:
        places, i = [None] * 4, 4
    while i < len(plain):
        places.append(at)
        if plain[i] != "يا" or i + 1 == len(plain):
            at += 1
        i += 1
    return places


class Reciter:
    def __init__(self, name: str, mushaf: Mushaf, times: dict, fetch):
        self.name, self.mushaf, self.times, self.fetch = name, mushaf, times, fetch
        self.ayat: dict[tuple[int, int], list[int]] = {}
        for i, ref in enumerate(mushaf.refs):
            self.ayat.setdefault(ref, []).append(i)

    def cuts(self, quote: str) -> list[tuple[int, int, float | None, float | None]]:
        """(sura, aya, from, to) in seconds for each ayah the quote runs through; None is the file's edge."""
        why = "not in the mushaf"
        for span in self.mushaf._spans(_tokens(quote)):
            try:
                return [self._cut(ref, span) for ref in dict.fromkeys(self.mushaf.refs[i] for i in span)]
            except NoRecitation as exc:
                why = str(exc)
        raise NoRecitation(why)

    def _cut(self, ref, span):
        whole = self.ayat[ref]
        places = joined([self.mushaf.plain[i] for i in whole], *ref)
        said = [p for i, p in zip(whole, places) if i in span and p is not None]
        count = max(p for p in places if p is not None) + 1
        if not said:
            raise NoRecitation("only a basmala")
        first, last = said[0], said[-1]
        if first == 0 and last == count - 1:
            return (*ref, None, None)
        segments = self.times.get(ref) or []
        if not segments or max(s[1] for s in segments) != count:
            raise NoRecitation(f"no word times for {ref[0]}:{ref[1]}")
        starts = [s for s in segments if s[0] == first]
        ends = [s for s in segments if s[1] == last + 1]
        if (first and not starts) or (last < count - 1 and not ends):
            raise NoRecitation(f"the times of {ref[0]}:{ref[1]} do not split there")
        return (*ref, starts[0][2] / 1000 if first else None, ends[-1][3] / 1000 if last < count - 1 else None)

    def __call__(self, quote: str) -> np.ndarray:
        waves = []
        for sura, aya, start, end in self.cuts(quote):
            wave = self.fetch(self.name, sura, aya)
            a = quietest(wave, start) if start is not None else 0
            b = quietest(wave, end) if end is not None else len(wave)
            waves += [faded(wave[a:b]), np.zeros(int(0.25 * RATE), np.float32)]
        return np.concatenate(waves[:-1])


def quietest(wave: np.ndarray, at: float, reach: float = 0.12) -> int:
    """The quietest moment near a word's edge, since the times are off by a tenth of a second."""
    size = int(0.02 * RATE)
    spots = range(max(0, int((at - reach) * RATE)), max(1, min(len(wave) - size, int((at + reach) * RATE))), size // 4)
    return min(spots, key=lambda s: float(np.square(wave[s : s + size]).sum()), default=int(at * RATE)) + size // 2


def faded(wave: np.ndarray, rise: float = 0.015, fall: float = 0.06) -> np.ndarray:
    wave = wave.copy()
    up, down = min(len(wave), int(rise * RATE)), min(len(wave), int(fall * RATE))
    wave[:up] *= np.linspace(0, 1, up, dtype=np.float32)
    wave[len(wave) - down :] *= np.linspace(1, 0, down, dtype=np.float32)
    return wave


def decode(audio: bytes) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", "-", "-f", "f32le", "-ac", "1", "-ar", str(RATE), "-"],
                         input=audio, check=True, capture_output=True).stdout
    return np.frombuffer(raw, np.float32)


def download(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "book-podcast"})
    with urllib.request.urlopen(request, timeout=60) as answer:
        return answer.read()


def open_reciter(name: str, mushaf: Mushaf, store: Path) -> Reciter:
    store = Path(store)
    store.mkdir(parents=True, exist_ok=True)

    def kept(file: str, url: str) -> bytes:
        path = store / file
        if not path.exists():
            path.write_bytes(download(url))
        return path.read_bytes()

    with zipfile.ZipFile(io.BytesIO(kept("times.zip", TIMES))) as z:
        rows = json.loads(z.read(f"{name}.json"))
    times = {(r["surah"], r["ayah"]): r.get("segments") for r in rows}

    def fetch(reciter: str, sura: int, aya: int) -> np.ndarray:
        return decode(kept(f"{reciter}-{sura:03d}{aya:03d}.mp3", AYAH.format(reciter=reciter, sura=sura, aya=aya)))

    return Reciter(name, mushaf, times, fetch)
