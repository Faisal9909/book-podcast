"""Record one short verse phrase until the ending of its first word is clearly right: python phrase.py SEED OUT

The narrator turns «تنزيلَ» to «تنزيلُ». Many short readings under several spellings are heard, and the one whose
vowel is furthest from the wrong one is kept, whole and without the word that leads into it."""
import json
import sys
import time
from pathlib import Path

import soundfile

import trial_tools
from bookpod.listen import faults, stray, whisper
from bookpod.narrate import level
from bookpod.reciter import faded, quietest
from bookpod.sounds import Ear
from bookpod.voice import RATE
from bookpod.vox import voxcpm
from spoken import verse

# the spaces give every part its own seeds, and the narrator never sees them
part, out, start = int(sys.argv[1]), Path(sys.argv[2]), time.time()
config = json.loads(Path("config.json").read_text(encoding="utf-8"))["voxcpm"]
say, hear, ear = voxcpm(config["model"], Path("books-data") / config["sample"]), whisper(), Ear()
text = verse()[1]
lead, first, rest = text.split(" ", 2)
stem = first.rstrip("\u064e")
WAYS = [text, f"{lead}، {first} {rest}", f"{lead} {stem}\u064e{rest.replace('الْ', 'لْ', 1)}", f"{lead} {stem}\u064eا {rest.replace('الْ', 'لْ', 1)}",
        f"اقْرَأْ {first} {rest}", f"{lead} تَعَالَى {first} {rest}"]
out.mkdir()
best = None
for t in range(60):
    if time.time() - start > 45 * 60:
        break
    way = (t + part) % len(WAYS)
    wave, _, broken = trial_tools.whole(say(WAYS[way] + " " * part))
    said = [text, text, text, text, WAYS[4], WAYS[5]][way]
    heard = hear(wave)
    _, fit, found = ear.compare(wave, said)
    names = said.split()
    n = names.index(first)
    ending = max([g for k, what, g in found if k == n and what.startswith("a|")], default=-9.0)
    others = [f"{names[k]} {what}" for k, what, g in found if g > 0 and not (k == n and what.startswith("a|"))]
    wrong = faults(said, heard) + (["stray"] if stray(wave, heard) else []) + (["cut"] if broken else []) + others
    print(f"TRY {t} way {way}: ending {ending:.1f} fit {fit:.3f} {wrong or 'PASS'}", flush=True)
    if not wrong and (best is None or ending < best[0]):
        best = (ending, level(wave), n, way, said)
        if ending < -3:
            break
ending, wave, n, way, said = best
x, y = ear.gap(wave, said, n - 1)
cut = quietest(wave, (x + y) / 2, max(0.06, (y - x) / 2))
print(f"KEPT way {way} ending {ending:.1f} gap {x:.2f}-{y:.2f} cut {cut / RATE:.2f} of {len(wave) / RATE:.2f}", flush=True)
soundfile.write(out / f"{part}-whole-w{way}.wav", wave, RATE)
soundfile.write(out / f"{part}-cut-w{way}.wav", faded(wave[cut:]), RATE)
