"""An abridged tafsir of one sura as a podcast channel. See TAFSIR.md for the whole method.

python sura.py text  TEXT BOOK SURA       write the lessons of TEXT as episodes, and list their pieces
python sura.py cuts  FULL.mp3 BOOK CUTS   find where each lesson's verses begin and end in the recitation
python sura.py join  FULL.mp3 BOOK CUTS TAKES OUT   put every episode together
python sura.py feed  BOOK OUT URL TITLE DESCRIPTION   write OUT/feed.xml for the episodes in OUT

TEXT has a line "## FIRST LAST TITLE" before each lesson, and a paragraph on each line after it."""
import json
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from xml.sax.saxutils import escape

import numpy as np

from bookpod.narrate import PAUSE, level
from bookpod.reciter import AYAH, decode, download, faded, quietest
from bookpod.voice import RATE
from lessons import lines

RECITER = json.loads((Path(__file__).parent / "config.json").read_text(encoding="utf-8"))["voxcpm"]["reciter"]


def episodes(book):
    return [json.loads(f.read_text(encoding="utf-8")) for f in sorted((Path(book) / "episodes").glob("ep*.json"))]


def text(source, book, sura):
    (Path(book) / "episodes").mkdir(parents=True, exist_ok=True)
    for n, block in enumerate(re.split(r"^## ", Path(source).read_text(encoding="utf-8"), flags=re.M)[1:], 1):
        head, *paragraphs = block.strip().split("\n")
        first, last, title = head.split(" ", 2)
        (Path(book) / f"episodes/ep{n:03d}.json").write_text(json.dumps({
            "n": n, "title": title, "sura": int(sura), "verses": [int(first), int(last)],
            "paragraphs": [p for p in paragraphs if p.strip()]}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        pieces = lines(book, n)
        print(n, [int(first), int(last)], len(pieces), "pieces")
        for i, (piece, _) in enumerate(pieces):
            bare = [w for w in piece.split() if re.search("[بتثجحخدذرزسشصضطظعغفقكمنهءأإؤئ](?![\u064b-\u0652])", w)]
            drawn = [w for w in piece.split() if re.match("[وف]\u064eا[^ل]\u0652|ف\u064eال[^ل]", w)]
            if bare or drawn:
                print(f"  {n}.{i} unmarked {bare} the narrator may draw out {drawn}")


def find(whole, part, rate):
    """Where the part is in the whole, in seconds, and how alike they are there."""
    size = 1 << int(np.ceil(np.log2(len(whole) + len(part))))
    score = np.fft.irfft(np.fft.rfft(whole, size) * np.conj(np.fft.rfft(part, size)), size)[: len(whole) - len(part) + 1]
    power = np.r_[0, np.cumsum(whole.astype(float) ** 2)]
    score = score / np.sqrt((power[len(part) :] - power[: len(score)]) * (part.astype(float) ** 2).sum() + 1e-9)
    return int(score.argmax()) / rate, float(score.max())


def cuts(full, book, out):
    whole, step, found = decode(Path(full).read_bytes()), 3, []
    for e in episodes(book):
        verse = decode(download(AYAH.format(reciter=RECITER, sura=e["sura"], aya=e["verses"][0])))
        loud = np.flatnonzero(np.abs(verse) > 0.01)
        at, alike = find(whole[::step], verse[loud[0] : loud[-1]][::step], RATE // step)
        assert alike > 0.8, f"verse {e['verses'][0]} was not found in the recitation"
        found.append(0.0 if e["verses"][0] == 1 else quietest(whole, at - 0.04, 0.1) / RATE)
    ends = [*found[1:], len(whole) / RATE]
    Path(out).write_text(json.dumps([[round(a, 3), round(b, 3)] for a, b in zip(found, ends)]))
    print(Path(out).read_text())


def join(full, book, times, takes, out):
    import soundfile

    whole, silence = decode(Path(full).read_bytes()), lambda s: np.zeros(int(RATE * s), np.float32)
    Path(out).mkdir(exist_ok=True)
    for e, (a, b) in zip(episodes(book), json.loads(Path(times).read_text())):
        n, recited = e["n"], whole[int(a * RATE) : int(b * RATE)]
        recited = recited[max(0, int(np.argmax(np.abs(recited) > 0.01)) - RATE // 10) :]
        waves = [silence(0.4), level(faded(recited, 0.03, 0.2)), silence(1.0)]
        for i, (_, pause) in enumerate(lines(book, n)):
            take = Path(takes) / f"{n:02d}-{i:02d}-pass.wav"
            assert take.exists(), f"no right reading of {n}.{i}"
            waves += [soundfile.read(take, dtype="float32")[0], silence(PAUSE[pause])]
        raw, wave = Path(out) / "episode.wav", np.concatenate([*waves, silence(1.0)])
        soundfile.write(raw, wave, RATE)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", raw, "-ac", "1", "-ar", str(RATE), "-b:a", "64k",
                        "-metadata", f"title={e['title']}", "-metadata", f"track={n}", Path(out) / f"{n:02d}.mp3"], check=True)
        raw.unlink()
        print(n, round(len(wave) / RATE), "s")


def feed(book, out, url, title, about):
    from mutagen.mp3 import MP3

    info, start, items = json.loads((Path(book) / "book.json").read_text(encoding="utf-8")), datetime.now(timezone.utc) - timedelta(hours=3), ""
    for e in episodes(book):
        n, file = e["n"], Path(out) / f"{e['n']:02d}.mp3"
        items += f"""<item><title>{escape(e["title"])}</title><description>{escape(e["title"])}</description>
<enclosure url="{url}/{file.name}" length="{file.stat().st_size}" type="audio/mpeg"/>
<guid isPermaLink="false">{Path(book).name}-{n:02d}</guid><pubDate>{format_datetime(start + timedelta(minutes=n))}</pubDate>
<itunes:episode>{n}</itunes:episode><itunes:duration>{round(MP3(file).info.length)}</itunes:duration></item>
"""
    (Path(out) / "feed.xml").write_text(f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd">
<channel><title>{escape(title)}</title><link>{info["source"]}</link><language>ar</language>
<description>{escape(about)}</description>
<itunes:author>{escape(info["author"])}</itunes:author><itunes:type>serial</itunes:type>
<itunes:image href="{url}/cover.jpg"/>
<itunes:category text="Religion &amp; Spirituality"><itunes:category text="Islam"/></itunes:category>
<itunes:explicit>false</itunes:explicit><itunes:block>Yes</itunes:block>
{items}</channel></rss>
""", encoding="utf-8")


if __name__ == "__main__":
    {"text": text, "cuts": cuts, "join": join, "feed": feed}[sys.argv[1]](*sys.argv[2:])
