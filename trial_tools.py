"""Trimming shared by the trial and the probe."""
import numpy as np

from bookpod.voice import RATE

STEP = RATE // 50


def loudness(wave):
    n = len(wave) // STEP
    return np.sqrt(np.square(wave[: n * STEP]).reshape(n, STEP).mean(1))


def whole(wave):
    """Trim the silence only, and say how much the usual trim would have cut from the end."""
    loud = loudness(wave)
    floor = max(np.percentile(loud, 5) * 2, loud.max() * 0.004)
    on = np.where(loud > floor)[0]
    start, end = max(0, on[0] * STEP - RATE // 20), min(len(wave), (on[-1] + 1) * STEP + RATE // 8)
    usual = np.where(np.abs(wave) > max(np.abs(wave).max() * 0.03, 1e-4))[0][-1] + int(RATE * 0.03)
    faint = max(0, (on[-1] + 1) * STEP - usual) / RATE
    broken = loud[-2:].max() > loud.max() * 0.05  # the sound stops while a word is still being said
    out = wave[start:end].copy()
    fade = min(len(out), RATE // 25)
    out[-fade:] *= np.linspace(1, 0, fade, dtype=np.float32)
    return out, faint, broken


def closed(wave, end):
    """Whether the sound that stops at `end` (seconds) is an m or n with no vowel after it.

    The listener learnt from the Quran and hears the ending it knows even where nothing was said, as in
    «الرحيم» before «مالك يوم الدين». A nasal has next to nothing at 1700-3600 Hz, a vowel does."""
    from numpy.fft import rfft, rfftfreq

    size, cut = int(RATE * 0.03), int(end * RATE)
    part = wave[max(0, cut - int(RATE * 0.6)) : cut]
    if len(part) < size * 4:
        return False
    freq, high, low = rfftfreq(2048, 1 / RATE), [], []
    for s in range(0, len(part) - size, STEP):
        power = np.abs(rfft(part[s : s + size] * np.hanning(size), 2048)) ** 2
        high.append(10 * np.log10(power[(freq > 1700) & (freq < 3600)].sum() + 1e-9))
        low.append(10 * np.log10(power[(freq > 80) & (freq < 700)].sum() + 1e-9))
    high, low = np.array(high), np.array(low)
    heard = low > low.max() - 30
    vowel = np.flatnonzero(heard & (high > high[heard].max() - 14))
    after = np.flatnonzero(heard[vowel[-1] + 1 :])
    return len(after) >= 4  # the closed lips are heard for 0.08 s, and nothing opens after them
