"""An abridged tafsir of one sura as a podcast channel. See TAFSIR.md for the whole method.

python sura.py text  TEXT BOOK SURA       write the lessons of TEXT as episodes, and list their pieces
python sura.py cuts  FULL.mp3 BOOK CUTS [FIRST]   find where each lesson's verses begin and end in the recitation
python sura.py join  FULL.mp3 BOOK CUTS TAKES OUT [FIRST]   put together every episode whose pieces are all right; channel.py lists them

FIRST is the lesson to begin at: the ones before it are left as they were found or put together before.
TEXT has a line "## FIRST LAST TITLE" before each lesson, and a paragraph on each line after it."""
import json
import re
import subprocess
import sys
from pathlib import Path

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
            drawn = [w for w in piece.split() if re.match("[وف]\u064eا[^ل]\u0652|ف\u064eال[^ل]|[وف]\u064eال\u0650ا", w)]
            if bare or drawn:
                print(f"  {n}.{i} unmarked {bare} the narrator may draw out {drawn}")


def find(whole, part, rate):
    """Where the part is in the whole, in seconds, and how alike they are there."""
    size = 1 << int(np.ceil(np.log2(len(whole) + len(part))))
    score = np.fft.irfft(np.fft.rfft(whole, size) * np.conj(np.fft.rfft(part, size)), size)[: len(whole) - len(part) + 1]
    power = np.r_[0, np.cumsum(whole.astype(float) ** 2)]
    score = score / np.sqrt((power[len(part) :] - power[: len(score)]) * (part.astype(float) ** 2).sum() + 1e-9)
    return int(score.argmax()) / rate, float(score.max())


def span(whole, verse, after, rate):
    """(start, end, how alike) in seconds of a verse recited after a moment, by its first and last six seconds."""
    loud = np.flatnonzero(np.abs(verse) > 0.01)
    verse, size = verse[loud[0] : loud[-1]], int(6 * rate)
    part = whole[int(after * rate) : int((after + 700) * rate) + len(verse)]
    late = max(0, len(verse) - size)
    (a, x), (b, y) = find(part, verse[:size], rate), find(part, verse[late:], rate)
    return after + a, after + b + (len(verse) - late) / rate, min(x, y)


def cuts(full, book, out, first=1):
    from concurrent.futures import ThreadPoolExecutor

    first = int(first)
    step, rate, lessons = 6, RATE / 6, episodes(book)[first - 1 :]
    known = json.loads(Path(out).read_text())[: first - 1] if first > 1 else []
    whole = decode(Path(full).read_bytes())
    thin = lambda wave: wave[: len(wave) // step * step].reshape(-1, step).mean(1)
    verses = sorted({v for e in lessons for v in (e["verses"][0], e["verses"][0] - 1, e["verses"][1]) if v})
    get = lambda v: thin(decode(download(AYAH.format(reciter=RECITER, sura=lessons[0]["sura"], aya=v))))
    with ThreadPoolExecutor(8) as pool:
        recited = dict(zip(verses, pool.map(get, verses)))
    low, at, after = thin(whole), {}, max(0.0, known[-1][0] - 1) if known else 0.0
    for v in verses:
        at[v] = span(low, recited[v], after, rate)
        assert at[v][2] > 0.7, f"verse {v} was not found in the recitation: {at[v]}"
        after = at[v][0]
    times = []
    for e in lessons:
        begin, last = e["verses"]
        if begin > 1:  # found twice over: where it begins, and where the one before it ends
            ends, starts = at[begin - 1][1], at[begin][0]
            between = np.abs(low[int((ends + 0.05) * rate) : int((starts - 0.05) * rate)])
            silent = ends < starts < ends + 1.5 and between.max(initial=0) < 0.03  # the reciter stopped for longer
            assert abs(starts - ends) < 0.3 or silent, f"verse {begin} does not follow the one before it"
        a = 0.0 if begin == 1 else quietest(whole, at[begin][0] - 0.04, 0.1) / RATE
        b = at[last][1]  # the next verse may begin at once, unless the sura is over
        times.append([a, len(whole) / RATE if len(whole) / RATE - b < 2 else quietest(whole, b, 0.1) / RATE])
    times = known + times
    for here, after in zip(times, times[1:]):
        here[1] = after[0]
    Path(out).write_text(json.dumps([[round(a, 3), round(b, 3)] for a, b in times]))
    print(Path(out).read_text())


def join(full, book, times, takes, out, first=1):
    import soundfile

    whole, silence = decode(Path(full).read_bytes()), lambda s: np.zeros(int(RATE * s), np.float32)
    Path(out).mkdir(exist_ok=True)
    for e, (a, b) in zip(episodes(book), json.loads(Path(times).read_text())):
        if e["n"] < int(first):
            continue
        n, recited = e["n"], whole[int(a * RATE) : int(b * RATE)]
        pieces = lines(book, n)
        missing = [i for i in range(len(pieces)) if not (Path(takes) / f"{n:02d}-{i:02d}-pass.wav").exists()]
        if missing:
            print(n, "waits for pieces", missing)
            continue
        recited = recited[max(0, int(np.argmax(np.abs(recited) > 0.01)) - RATE // 10) :]
        waves = [silence(0.4), level(faded(recited, 0.03, 0.2)), silence(1.0)]
        for i, (_, pause) in enumerate(pieces):
            take = Path(takes) / f"{n:02d}-{i:02d}-pass.wav"
            waves += [soundfile.read(take, dtype="float32")[0], silence(PAUSE[pause])]
        raw, wave = Path(out) / "episode.wav", np.concatenate([*waves, silence(1.0)])
        soundfile.write(raw, wave, RATE)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", raw, "-ac", "1", "-ar", str(RATE), "-b:a", "64k",
                        "-metadata", f"title={e['title']}", "-metadata", f"track={n}", Path(out) / f"{e['sura']:03d}-{n:02d}.mp3"], check=True)
        raw.unlink()
        print(n, round(len(wave) / RATE), "s")


if __name__ == "__main__":
    {"text": text, "cuts": cuts, "join": join}[sys.argv[1]](*sys.argv[2:])
