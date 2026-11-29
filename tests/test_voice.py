import tempfile
import unittest
from pathlib import Path

import numpy as np

from bookpod.synth import BadSegment, render_episode
from bookpod.voice import LIMIT, PAUSE, RATE, Segment, plan, suspicious

LONG = "كَلِمَةٌ طَوِيلَةٌ فِي جُمْلَةٍ لَا تَنْتَهِي " * 12


def voices(text):
    return [s.voice for s in plan(text)]


class Plan(unittest.TestCase):
    def test_verse_goes_to_hamed(self):
        self.assertEqual(
            voices("قَالَ تَعَالَى ﴿الْحَمْدُ لِلَّهِ﴾ فَدَلَّ عَلَى ذَلِكَ"), ["fasih", "hamed", "fasih"]
        )

    def test_verse_text_has_no_brackets(self):
        self.assertEqual(plan("﴿الْحَمْدُ لِلَّهِ﴾")[0].text, "الْحَمْدُ لِلَّهِ")

    def test_punctuation_between_verses_is_not_a_segment(self):
        self.assertEqual(voices("﴿الْحَمْدُ لِلَّهِ﴾، ﴿مَالِكِ يَوْمِ الدِّينِ﴾."), ["hamed", "hamed"])

    def test_no_segment_over_limit(self):
        self.assertTrue(all(len(s.text) <= LIMIT for s in plan(LONG)))

    def test_no_word_lost(self):
        text = "أَوَّلُ الْكَلَامِ. ثُمَّ جُمْلَةٌ، وَأُخْرَى؛ " + LONG.strip() + "."
        self.assertEqual(" ".join(s.text for s in plan(text)).split(), text.split())

    def test_paragraph_ends_with_a_paragraph_pause(self):
        self.assertEqual([s.boundary for s in plan("فِقْرَةٌ.\nفِقْرَةٌ ثَانِيَةٌ.")], ["paragraph", "paragraph"])

    def test_heading_without_punctuation_gets_a_full_stop(self):
        self.assertEqual(plan("الْمُقَدِّمَةُ")[0].text, "الْمُقَدِّمَةُ.")

    def test_verse_at_the_end_keeps_the_paragraph_pause(self):
        self.assertEqual(plan("قَالَ ﴿الْحَمْدُ لِلَّهِ﴾")[-1].boundary, "paragraph")


class Suspicious(unittest.TestCase):
    def segments(self, n):
        return [Segment("كلمة " * 20, "fasih", "sentence")] * n

    def test_truncated_segment_flagged(self):
        self.assertEqual(suspicious(self.segments(5), [8, 8, 2, 8, 8]), [2])

    def test_rambling_segment_flagged(self):
        self.assertEqual(suspicious(self.segments(5), [8, 8, 8, 25, 8]), [3])

    def test_short_segment_is_not_judged_by_speed(self):
        segs = self.segments(4) + [Segment("نعم.", "fasih", "sentence")]
        self.assertEqual(suspicious(segs, [8, 8, 8, 8, 1.5]), [])

    def test_silent_segment_flagged_even_when_short(self):
        segs = self.segments(4) + [Segment("نعم.", "fasih", "sentence")]
        self.assertEqual(suspicious(segs, [8, 8, 8, 8, 0.02]), [4])

    def test_voices_are_judged_apart(self):
        segs = self.segments(4) + [Segment("كلمة " * 20, "hamed", "sentence")] * 4
        self.assertEqual(suspicious(segs, [8] * 4 + [3] * 4), [])


def tone(seconds):
    return np.full(int(seconds * RATE), 0.1, np.float32)


class Render(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.segments = [Segment("كلمة " * 20, "fasih", "sentence") for _ in range(4)]
        self.calls = 0

    def speak(self, seconds):
        def say(text):
            self.calls += 1
            return tone(seconds[min(self.calls - 1, len(seconds) - 1)])

        return {"fasih": say, "hamed": say}

    def test_joins_segments_with_pauses(self):
        wav = render_episode(self.segments, self.speak([2]), self.dir)
        self.assertAlmostEqual(len(wav) / RATE, 4 * (2 + PAUSE["sentence"]), places=2)

    def test_stops_after_a_batch_and_resumes(self):
        self.assertIsNone(render_episode(self.segments, self.speak([2]), self.dir, batch=3))
        self.assertIsNotNone(render_episode(self.segments, self.speak([2]), self.dir, batch=3))
        self.assertEqual(self.calls, 4)

    def test_bad_segment_is_said_again(self):
        wav = render_episode(self.segments, self.speak([2, 2, 0.1, 2, 2]), self.dir)
        self.assertEqual(self.calls, 5)
        self.assertAlmostEqual(len(wav) / RATE, 4 * (2 + PAUSE["sentence"]), places=2)

    def test_stubborn_segment_fails_by_number(self):
        with self.assertRaises(BadSegment) as caught:
            render_episode(self.segments, self.speak([2, 2, 0.1, 2, 0.1, 0.1]), self.dir)
        self.assertIn("3", str(caught.exception))
        self.assertNotIn("كلمة", str(caught.exception))

    def test_changed_text_is_not_taken_from_the_old_recording(self):
        render_episode(self.segments, self.speak([2]), self.dir)
        self.segments[1] = Segment("نص آخر " * 20, "fasih", "sentence")
        render_episode(self.segments, self.speak([2]), self.dir)
        self.assertEqual(self.calls, 5)


if __name__ == "__main__":
    unittest.main()
