"""Record one episode: python -m bookpod.synth FASIH_REPO WEIGHTS EPISODE.json OUT.wav

XTTS on CPU keeps about 90 MB for every piece it makes, so the process makes BATCH pieces, exits
with code 3, and is started again; finished pieces are on disk. Nothing printed holds book text.
"""
import asyncio
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

from .voice import PAUSE, RATE, Segment, plan, suspicious

BATCH = int(os.environ.get("FASIH_BATCH", "40"))
TRIES = 3
VERSE_VOICE = os.environ.get("VERSE_VOICE", "ar-SA-HamedNeural")


class BadSegment(RuntimeError):
    pass


def _part(parts: Path, n: int, segment: Segment) -> Path:
    key = hashlib.sha1(f"{segment.voice}|{segment.text}".encode()).hexdigest()[:10]
    return parts / f"{n:04d}-{key}.npy"


def render_episode(segments: list[Segment], speak: dict, parts: Path, batch: int = 10**9):
    """The whole episode as one wave, or None when `batch` new pieces were made and more remain."""
    parts = Path(parts)
    parts.mkdir(parents=True, exist_ok=True)
    files = [_part(parts, n, s) for n, s in enumerate(segments, 1)]
    made = 0
    while True:
        for n, (segment, file) in enumerate(zip(segments, files), 1):
            if file.exists():
                continue
            if made >= batch:
                print(f"{sum(f.exists() for f in files)}/{len(files)} pieces", flush=True)
                return None
            wave = np.asarray(speak[segment.voice](segment.text), np.float32)
            tmp = file.with_suffix(".tmp.npy")
            np.save(tmp, wave)
            os.replace(tmp, file)
            made += 1
        waves = [np.load(f) for f in files]
        bad = suspicious(segments, [len(w) / RATE for w in waves])
        if not bad:
            break
        for i in bad:
            tries = files[i].with_suffix(".tries")
            count = int(tries.read_text()) + 1 if tries.exists() else 2
            if count > TRIES:
                raise BadSegment(f"piece {i + 1} of {len(files)} still looks wrong after {TRIES} tries")
            tries.write_text(str(count))
            files[i].unlink()
    out = []
    for segment, wave in zip(segments, waves):
        out += [wave, np.zeros(int(RATE * PAUSE[segment.boundary]), np.float32)]
    return np.concatenate(out)


def trim(wave: np.ndarray, keep: float = 0.03, soft: float = 0.3) -> np.ndarray:
    """Drop the silence a voice leaves at both ends, and keep the whole of the first and last sounds.

    A closing h or hamza is far quieter than the word before it, so past the last loud point the wave
    is followed down until it is really quiet, for `soft` seconds at most, and then faded out."""
    if not len(wave):
        return wave
    level = np.abs(wave)
    top = level.max()
    loud = np.where(level > max(top * 0.03, 1e-4))[0]
    if not len(loud):
        return wave[:0]
    pad, step, quiet = int(RATE * keep), int(RATE * 0.01), max(top * 0.003, 1e-5)

    def follow(at: int, way: int) -> int:
        for _ in range(int(soft / 0.01)):
            block = wave[at : at + step] if way > 0 else wave[max(0, at - step) : at]
            if not len(block) or float(np.sqrt(np.square(block).mean())) < quiet:
                break
            at += way * step
        return at

    out = wave[max(0, follow(loud[0], -1) - pad) : follow(loud[-1] + 1, 1) + pad].copy()
    edge = min(int(RATE * 0.015), len(out) // 2)
    if edge:
        out[:edge] *= np.linspace(0, 1, edge, dtype=out.dtype)
        out[-edge:] *= np.linspace(1, 0, edge, dtype=out.dtype)
    return out


# ---------------------------------------------------------------- the two voices


def hamed(text: str) -> np.ndarray:
    import edge_tts

    with tempfile.TemporaryDirectory() as tmp:
        mp3 = f"{tmp}/v.mp3"
        for attempt in range(3):
            try:
                asyncio.run(edge_tts.Communicate(text, VERSE_VOICE).save(mp3))
                break
            except Exception as exc:  # noqa: BLE001 - the library raises several types
                if attempt == 2:
                    raise RuntimeError(f"verse voice failed: {type(exc).__name__}") from None
        raw = subprocess.run(
            ["ffmpeg", "-v", "error", "-i", mp3, "-f", "f32le", "-ac", "1", "-ar", str(RATE), "-"],
            check=True, capture_output=True,
        ).stdout
    return trim(np.frombuffer(raw, np.float32))


def fasih(repo: str, weights: str):
    """Loads the model on the first call; returns the speaking function."""
    state = {}

    def load():
        import torch
        from TTS.tts.configs.xtts_config import XttsConfig
        from TTS.tts.models.xtts import Xtts

        sys.path.insert(0, os.path.join(repo, "src"))
        from tts.text.chunk import chunk_text
        from tts.text.pipeline import TextPipeline

        torch.set_num_threads(os.cpu_count())
        config = XttsConfig()
        config.load_json(f"{weights}/config.json")
        model = Xtts.init_from_config(config)
        model.load_checkpoint(config, checkpoint_path=f"{weights}/model.pth", vocab_path=f"{weights}/vocab.json",
                              use_deepspeed=False)
        model.eval()
        latents = torch.load(f"{weights}/speaker_latents.pt", map_location="cpu")
        state.update(torch=torch, model=model, pipe=TextPipeline(diacritizer=None), chunk=chunk_text,
                     cond=latents["gpt_cond_latent"], speaker=latents["speaker_embedding"])

    def say(text: str) -> np.ndarray:
        if not state:
            load()
        try:
            ready = state["pipe"].prepare_inference_text(text, diac_threshold=0.0)
        except RuntimeError:
            ready = text
        pieces = state["chunk"](ready, 160) if len(ready) > 160 else [ready]
        waves = []
        with state["torch"].inference_mode():
            for piece in pieces:
                out = state["model"].inference(piece, "ar", state["cond"], state["speaker"], temperature=0.65,
                                               repetition_penalty=2.0, enable_text_splitting=False)
                waves.append(trim(np.asarray(out["wav"], np.float32)))
        return np.concatenate(waves)

    return say


def main(argv: list[str]) -> int:
    import soundfile

    repo, weights, episode, out = (os.path.abspath(a) for a in argv)
    paragraphs = json.loads(Path(episode).read_text(encoding="utf-8"))["paragraphs"]
    segments = plan("\n".join(paragraphs))
    voices = {"fasih": fasih(repo, weights), "hamed": hamed}
    os.chdir(repo)  # Fasih's text front end reads files by relative path
    wave = render_episode(segments, voices, Path(out + ".parts"), BATCH)
    if wave is None:
        return 3
    soundfile.write(out, wave, RATE)
    print(f"{len(segments)} pieces, {len(wave) / RATE / 60:.1f} minutes", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
