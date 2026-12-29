"""Is a word's ending said wrong, or only heard wrong? Says the clause several ways, among them wrong on
purpose, and asks the listener about it alone and followed by what comes next."""
import json
import sys
from pathlib import Path

import numpy as np
import soundfile

from bookpod.sounds import Ear, ctc, sounds
from bookpod.voice import RATE
from bookpod.vox import voxcpm
from trial_tools import loudness, whole

LEAD = "وَهُوَ كَوْنُهُ رَبَّ الْعَالَمِينَ، وَالرَّحْمَنَ "
NEXT = "وَمَالِكَ يَوْمِ الدِّينِ."
SAY = {
    "sukun": LEAD + "الرَّحِيمْ.",
    "none": LEAD + "الرَّحِيم.",
    "fatha": LEAD + "الرَّحِيمَ.",
    "kasra": LEAD + "الرَّحِيمِ.",
    "alone": "الرَّحِيمْ.",
    "karim": LEAD.replace("الرَّحْمَنَ", "الْعَزِيزَ") + "الْكَرِيمْ.",
}
way, out = sys.argv[1], Path(sys.argv[2])
config = json.loads(Path("config.json").read_text(encoding="utf-8"))["voxcpm"]
say, ear = voxcpm(config["model"], Path("books-data") / config["sample"]), Ear()
out.mkdir()
after = whole(say(NEXT))[0]


def ends(wave, text):
    """How much likelier each ending is than no vowel at all."""
    probs, said = ear.probs(wave), sounds(text)
    flat = [s for w in said for s in w]
    at = sum(map(len, said[: len(SAY[way].split())])) - 1
    if flat[at][2] == "end":
        flat = flat[:at] + flat[at + 1 :]
    else:
        at += 1  # no vowel is written: one is put after the last letter
    score = lambda new: ctc(probs, flat[:at] + new + flat[at:], ear.number, ear.number[""])
    base = score([])
    return {v: round(score([(frozenset([v, v * 2]), False, "")]) - base, 1) for v in "aiu"}, ear.heard(probs)


for k in range(3):
    wave = whole(say(SAY[way]))[0]
    soundfile.write(out / f"{way}-{k}.wav", wave, RATE)
    both = np.concatenate([wave, np.zeros(RATE // 8, np.float32), after])
    alone, heard = ends(wave, SAY[way])
    joined, _ = ends(both, SAY[way] + " " + NEXT)
    tail = np.round(loudness(wave)[-30:] / loudness(wave).max(), 3).tolist()
    print(f"PROBE {way} {k}: alone {alone} | joined {joined} | {heard} | tail {tail}", flush=True)
