"""Record a book with a Gemini voice, its verses from a reciter:

python -m bookpod.narrate DATA SLUG EPISODES HAVE.txt PARTS OUT

A request covers many paragraphs, because Google counts requests by the day. The prose between verses
is sent together and cut apart again afterwards. Everything recorded is heard back and compared with
the text. Finished pieces stay in PARTS, so a run that meets the day's limit goes on the next time.
Nothing printed holds book text.
"""
import base64
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np

from .compare import unify
from .listen import boundaries, faults, split, stray, whisper
from .quran import _ELLIPSIS, load
from .reciter import open_reciter
from .store import Book, read_json, write_text
from .synth import trim
from .textnorm import strip_diacritics, words
from .todo import missing
from .voice import RATE

API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
STYLE = "Read as a calm, warm Arabic audiobook narrator in clear Modern Standard Arabic, unhurried:"
SIZE = 2000  # letters in a request: a free key has ten a day, and a longer one drifts away from the voice
TRIES = 4
LOUD = 0.1  # the level every piece is brought to
PAUSE = {"comma": 0.15, "sentence": 0.38, "verse": 0.45, "paragraph": 0.8}
_VERSE = re.compile(r"﴿([^﴾]*)﴾")
_MISPLACED = re.compile(r"\s+([:،؛])(?=\S)")  # a mark that stuck to the word after it


class DayIsOver(RuntimeError):
    """The key's requests for today are used up."""


class NotRight(RuntimeError):
    pass


class Blocked(NotRight):
    """Gemini's filter stopped the passage. It mistakes talk of disbelief and sin for harm."""


class Uncut(NotRight):
    """The reading is right, but the places where verses go could not be found in it."""


def pieces(paragraphs: list[str]) -> list[tuple[str, str, str]]:
    """(kind, text, the pause after it) in order; kind is "prose" or "verse"."""
    out = []
    for line in (raw.strip() for p in paragraphs for raw in p.splitlines()):
        here = []
        for k, part in enumerate(_VERSE.split(line)):
            if k % 2:
                here += [("verse", v.strip()) for v in _ELLIPSIS.split(part) if words(v)]
            elif words(part):
                part = _MISPLACED.sub(r"\1 ", part.strip().lstrip(".،؛: "))
                here.append(("prose", part if part[-1] in ".؟!؛:،…" else part + "."))
        out += [(kind, text, "paragraph" if n == len(here) - 1 else "verse") for n, (kind, text) in enumerate(here)]
    return out


def shorter(parts: list[tuple[str, str, str]], size: int) -> list[tuple[str, str, str]]:
    """The same pieces, with prose over the size cut where a reader would pause."""
    out = []
    for kind, text, pause in parts:
        rest = text.strip()
        while kind == "prose" and len(strip_diacritics(rest)) > size:
            spots = []
            for mark, why in ((r"[.؟!؛:]\s+", "sentence"), (r"[،,]\s+", "comma"), (r"\s+(?=و)|\s+", "comma")):
                spots = [m.end() for m in re.finditer(mark, rest) if m.end() < len(rest)
                         and size * 0.4 <= len(strip_diacritics(rest[: m.end()])) <= size]
                if spots:
                    break
            if not spots:
                break
            out.append((kind, rest[: spots[-1]].strip(), why))
            rest = rest[spots[-1] :].strip()
        out.append((kind, rest if kind == "prose" else text, pause))
    return out


def requests(parts: list[tuple[str, str, str]], size: int = SIZE) -> list[list[int]]:
    """Which prose pieces are said together, by their numbers."""
    groups, letters = [], 0
    for i, (kind, text, _) in enumerate(parts):
        if kind != "prose":
            continue
        length = len(strip_diacritics(text))
        if groups and letters + length <= size:
            groups[-1].append(i)
            letters += length
        else:
            groups.append([i])
            letters = length
    return groups


def level(wave: np.ndarray) -> np.ndarray:
    """One loudness for the narrator and the reciter, whatever each recording's own."""
    power = np.square(wave[np.abs(wave) > 0.01])
    if not len(power):
        return wave
    gain = LOUD / float(np.sqrt(power.mean()))
    return wave * min(gain, 0.97 / float(np.abs(wave).max()))


def gemini(key: str, model: str, voice: str, sleep=time.sleep):
    def say(text: str) -> np.ndarray:
        body = json.dumps({
            "contents": [{"parts": [{"text": f"{STYLE}\n\n{text}"}]}],
            "safetySettings": [{"category": f"HARM_CATEGORY_{c}", "threshold": "BLOCK_NONE"} for c in (
                "HARASSMENT", "HATE_SPEECH", "SEXUALLY_EXPLICIT", "DANGEROUS_CONTENT")],
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}},
            },
        }).encode()
        silent = empty = 0
        for attempt in range(8):
            request = urllib.request.Request(API.format(model=model), data=body, headers={
                "Content-Type": "application/json", "x-goog-api-key": key})
            try:
                with urllib.request.urlopen(request, timeout=240) as answer:
                    found = json.load(answer)
                for part in (found.get("candidates") or [{}])[0].get("content", {}).get("parts", []):
                    if "inlineData" in part:
                        raw = base64.b64decode(part["inlineData"]["data"])
                        return np.frombuffer(raw, "<i2").astype(np.float32) / 32768
                first = (found.get("candidates") or [{}])[0]
                print("no audio:", first.get("finishReason"), found.get("promptFeedback", {}).get("blockReason"),
                      [sorted(p) for p in first.get("content", {}).get("parts", [])], found.get("usageMetadata"), flush=True)
                if first.get("finishReason") == "SAFETY" or found.get("promptFeedback", {}).get("blockReason"):
                    raise Blocked("the filter stopped it")
                empty += 1
                if empty == 3:
                    raise NotRight("no audio in 3 answers")
                sleep(5)
            except urllib.error.HTTPError as exc:
                error = exc.read().decode(errors="replace")
                print("answered", exc.code, re.findall(r'"(?:status|quotaId|quotaValue|retryDelay)":\s*"([^"]*)"', error),
                      flush=True)
                if exc.code == 429 and re.search("free_?tier", error, re.I):
                    print("the key is on the free tier", flush=True)
                if exc.code == 429 and re.search("PerDay|per day", error):
                    raise DayIsOver from None
                if exc.code not in (429, 500, 502, 503, 504):
                    reason = re.search(r'"status":\s*"(\w+)"', error)
                    raise SystemExit(f"Gemini refused: {exc.code} {reason.group(1) if reason else ''}") from None
                wait = re.search(r'"retryDelay":\s*"(\d+)', error)
                sleep(int(wait.group(1)) + 2 if wait else 20 * (attempt + 1))
            except (TimeoutError, urllib.error.URLError):
                silent += 1  # past the day's limit a free key is left waiting instead of refused
                if silent == 3:
                    raise DayIsOver from None
        raise NotRight("no audio after 8 requests")

    return say


def narrate(runs: list[str], say, hear, tries: int = TRIES, tiny: int = 0) -> list[np.ndarray]:
    """The runs said in one request, each as its own wave.

    A single run of up to `tiny` letters says too little for the listener to be sure of. When it never
    agrees, the closest reading is kept, unless words were added to it."""
    why, uncut, best = [], 0, (0.0, None)
    said = "".join(unify(w) for w in words(" ".join(runs)))
    for _ in range(tries):
        wave = trim(say("\n\n".join(runs)))
        heard = hear(wave)
        why = faults(" ".join(runs), heard) + (["sound outside the words"] if stray(wave, heard) else [])
        if why:
            if len(runs) == 1 and len(said) <= tiny and why == ["too different"]:
                got = "".join(unify(w) for h in heard for w in words(h.text))
                best = max(best, (SequenceMatcher(None, said, got, autojunk=False).ratio(), wave), key=lambda b: b[0])
            continue
        gaps = boundaries(runs, heard)
        if gaps is None:
            why, uncut = ["an edge was not heard"], uncut + 1
            if uncut == 2:
                raise Uncut(why[0])
            continue
        return [trim(w) for w in split(level(wave), gaps)]
    if best[0] >= 0.5:
        return [level(best[1])]
    raise NotRight(", ".join(why))


def spans(group: list[int]) -> list[list[int]]:
    """Pieces that follow each other with no verse between; they stay as they were said."""
    out = []
    for i in group:
        if out and out[-1][-1] == i - 1:
            out[-1].append(i)
        else:
            out.append([i])
    return out


def record(paragraphs: list[str], say, hear, recite, parts: Path, salt: str = "", size: int = SIZE,
           tries: int = TRIES, tiny: int = 0, apart: bool = False) -> np.ndarray:
    """apart: cut out every piece, for the right pause after each; without it only verses cut the reading."""
    parts = Path(parts)
    parts.mkdir(parents=True, exist_ok=True)
    plan = shorter(pieces(paragraphs), size)
    together = (lambda group: [[i] for i in group]) if apart else spans
    waves: dict[int, np.ndarray] = {}
    pauses = [pause for *_, pause in plan]
    todo = requests(plan, size)
    while todo:
        group = todo.pop(0)
        runs = [plan[i][1] for i in group]
        file = parts / (hashlib.sha256("\n".join([salt, *runs]).encode()).hexdigest()[:20] + ".npz")
        halves = file.with_suffix(".halves")  # a request already known to be stopped is not spent again
        if halves.exists():
            todo[:0] = [group[: len(group) // 2], group[len(group) // 2 :]]
            continue
        blocked = file.with_suffix(".blocked")
        if blocked.exists():
            raise Blocked("the filter stopped it on an earlier day")
        if file.exists():
            with np.load(file) as kept:
                said = [kept[f"r{k}"] for k in range(len(kept.files))]
        else:
            try:
                said = narrate(["\n\n".join(plan[i][1] for i in span) for span in together(group)], say, hear, tries, tiny)
            except NotRight as exc:
                if len(group) == 1:
                    if isinstance(exc, Blocked):
                        blocked.touch()
                    raise
                halves.touch()
                todo[:0] = [group[: len(group) // 2], group[len(group) // 2 :]]
                continue
            tmp = file.with_suffix(".tmp.npz")
            np.savez(tmp, **{f"r{k}": w for k, w in enumerate(said)})
            os.replace(tmp, file)
        if len(said) == len(group):  # also how the first recordings were kept
            waves.update(zip(group, said))
        else:
            for span, wave in zip(together(group), said):
                waves[span[0]], pauses[span[0]] = wave, pauses[span[-1]]
    out = []
    for i, (kind, text, _) in enumerate(plan):
        if kind == "prose" and i not in waves:  # said together with the piece before it
            continue
        out += [waves[i] if kind == "prose" else level(trim(recite(text))),
                np.zeros(int(RATE * PAUSE[pauses[i]]), np.float32)]
    return np.concatenate(out)


def in_turn(episodes: list[int], failures: dict[str, int]) -> list[int]:
    """Episodes that failed before come last, so they do not eat every day's requests."""
    return sorted(episodes, key=lambda n: (failures.get(str(n), 0), n))


def main(argv: list[str]) -> int:
    import soundfile

    data, slug, wanted, have, parts, out = argv
    here = Path(__file__).resolve().parent.parent
    config = json.loads((here / "config.json").read_text(encoding="utf-8"))["gemini"]
    book = Book.open(Path(data), slug)
    recite = open_reciter(config["reciter"], load(here / "data/quran-simple.txt"), Path(parts) / "quran")
    say = gemini(os.environ["GEMINI_API_KEY"], config["model"], config["voice"])
    hear = whisper()
    Path(out).mkdir(parents=True, exist_ok=True)
    tally = Path(parts) / "failures.json"
    failures = read_json(tally, {})
    for n in in_turn(missing(book, wanted, Path(have).read_text().split()), failures):
        try:
            wave = record(read_json(book.episode_file(n), {})["paragraphs"], say, hear, recite, Path(parts) / "said",
                          f"{config['model']}|{config['voice']}")
        except DayIsOver:
            print(f"today's requests ended at episode {n}; run again tomorrow", flush=True)
            break
        except NotRight as exc:
            print(f"episode {n} was left out: {exc}", flush=True)
            failures[str(n)] = failures.get(str(n), 0) + 1
            write_text(tally, json.dumps(failures))
            continue
        raw = Path(out) / "episode.wav"
        soundfile.write(raw, wave, RATE)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", raw, "-ac", "1", "-ar", str(RATE), "-b:a", "64k",
                        Path(out) / book.audio_name(n)], check=True)
        raw.unlink()
        print(f"episode {n}: {len(wave) / RATE / 60:.1f} minutes", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
