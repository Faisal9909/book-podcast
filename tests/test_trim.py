import unittest

import numpy as np

from bookpod.synth import trim
from bookpod.voice import RATE


def tone(seconds: float, size: float) -> np.ndarray:
    return (size * np.sin(2 * np.pi * 300 * np.arange(int(RATE * seconds)) / RATE)).astype(np.float32)


class Trim(unittest.TestCase):
    def test_quiet_ending_of_a_word_is_kept(self):
        silence = np.zeros(RATE, np.float32)
        out = trim(np.concatenate([silence, tone(0.5, 0.5), tone(0.15, 0.006), silence]))
        self.assertAlmostEqual(len(out) / RATE, 0.71, delta=0.03)
        self.assertGreater(np.abs(out[int(0.6 * RATE) : int(0.64 * RATE)]).max(), 0.004)

    def test_long_noise_after_the_words_is_not_followed_forever(self):
        out = trim(np.concatenate([tone(0.5, 0.5), tone(3, 0.006)]))
        self.assertLess(len(out) / RATE, 0.9)

    def test_ends_fade_and_silence_is_empty(self):
        self.assertEqual(trim(tone(0.5, 0.5))[-1], 0)
        self.assertEqual(len(trim(np.zeros(100, np.float32))), 0)


if __name__ == "__main__":
    unittest.main()
