import tempfile
import unittest
from pathlib import Path

import numpy as np

from bookpod.listen import Word, boundaries, faults, split
from bookpod.narrate import NotRight, narrate, pieces, record, requests
from bookpod.voice import RATE

TEXT = "هذا الكتاب ليس وعظا مجردا ولا دراسة نفسية منفصلة"


def heard(text, at=0.0, each=0.5):
    return [Word(w, at + i * each, at + i * each + each * 0.8) for i, w in enumerate(text.split())]


def SAID(text):
    """Sound as long as the words heard() makes of the same text."""
    return np.full(int((len(text.split()) * 0.5 + 0.3) * RATE), 0.2, np.float32)


class Pieces(unittest.TestCase):
    def test_verse_stands_alone(self):
        got = pieces(["قَالَ تَعَالَى: ﴿الْحَمْدُ لِلَّهِ﴾ فَدَلَّ."])
        self.assertEqual([(k, p) for k, _, p in got], [("prose", "verse"), ("verse", "verse"), ("prose", "paragraph")])

    def test_ellipsis_inside_a_verse_makes_two(self):
        self.assertEqual([k for k, *_ in pieces(["﴿الْحَمْدُ لِلَّهِ… مَالِكِ يَوْمِ الدِّينِ﴾"])], ["verse", "verse"])

    def test_punctuation_alone_is_dropped(self):
        self.assertEqual(len(pieces(["﴿الْحَمْدُ لِلَّهِ﴾.", "***"])), 1)

    def test_marks_left_by_a_verse_or_stuck_to_the_next_word_are_put_right(self):
        got = [t for k, t, _ in pieces(["قَالَ :هَذَا ﴿الْحَمْدُ لِلَّهِ﴾، الْفَاتِحَةُ"]) if k == "prose"]
        self.assertEqual(got, ["قَالَ: هَذَا.", "الْفَاتِحَةُ."])

    def test_requests_hold_every_prose_piece_once_and_stay_small(self):
        plan = pieces(["كلمة " * 40, "﴿الْحَمْدُ لِلَّهِ﴾", "كلمة " * 40, "كلمة " * 40])
        groups = requests(plan, 420)
        self.assertEqual(sum(groups, []), [0, 2, 3])
        self.assertEqual([len(g) for g in groups], [2, 1])


class Listen(unittest.TestCase):
    def test_true_recording_passes(self):
        self.assertEqual(faults(TEXT, heard(TEXT)), [])

    def test_a_misheard_letter_passes(self):
        self.assertEqual(faults(TEXT, heard(TEXT.replace("وعظا", "وعضا"))), [])

    def test_invented_words_are_caught(self):
        self.assertIn("extra words", faults(TEXT, heard(TEXT.replace("ليس", "ليس ماريا درسي كانين"))))

    def test_skipped_words_are_caught(self):
        self.assertIn("missing words", faults(TEXT, heard("هذا الكتاب ليس نفسية منفصلة")))

    def test_a_long_hole_is_caught(self):
        words = heard("هذا الكتاب ليس وعظا") + heard("مجردا ولا دراسة نفسية منفصلة", 9)
        self.assertIn("a hole", faults(TEXT, words))

    def test_figures_stand_for_number_words(self):
        self.assertEqual(faults(TEXT + " مئة وثمانية وثلاثون", heard(TEXT + " 138")), [])

    def test_boundary_lies_between_the_runs(self):
        self.assertEqual(boundaries(["هذا الكتاب", "ليس وعظا"], heard("هذا الكتاب ليس وعظا")), [(0.9, 1.0)])

    def test_unheard_edge_gives_no_boundary(self):
        self.assertIsNone(boundaries(["هذا الكتاب", "ليس وعظا"], heard("هذا وعظا")))

    def test_split_cuts_in_the_quiet(self):
        wave = np.full(2 * RATE, 0.2, np.float32)
        wave[int(0.95 * RATE) : int(1.05 * RATE)] = 0
        first, second = split(wave, [(0.9, 1.1)])
        self.assertAlmostEqual(len(first) / RATE, 1.0, places=1)
        self.assertEqual(len(first) + len(second), len(wave))


class Limits(unittest.TestCase):
    def test_the_days_limit_says_which_plan_the_key_is_on(self):
        import io
        import urllib.error
        from contextlib import redirect_stdout
        from unittest import mock

        from bookpod.narrate import DayIsOver, gemini

        body = b'{"error": {"details": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]}}'
        error = urllib.error.HTTPError("u", 429, "", {}, io.BytesIO(body))
        out = io.StringIO()
        with mock.patch("urllib.request.urlopen", side_effect=error), redirect_stdout(out):
            with self.assertRaises(DayIsOver):
                gemini("k", "m", "v", sleep=lambda s: None)(TEXT)
        self.assertIn("free tier", out.getvalue())


    def test_an_answer_without_audio_says_why_and_stops_early(self):
        import io
        from contextlib import redirect_stdout
        from unittest import mock

        from bookpod.narrate import gemini

        answers = []

        def answer(*a, **k):
            answers.append(1)
            return io.BytesIO(b'{"candidates": [{"finishReason": "OTHER"}]}')

        out = io.StringIO()
        with mock.patch("urllib.request.urlopen", side_effect=answer), redirect_stdout(out):
            with self.assertRaises(NotRight):
                gemini("k", "m", "v", sleep=lambda s: None)(TEXT)
        self.assertIn("OTHER", out.getvalue())
        self.assertNotIn("هذا", out.getvalue())
        self.assertEqual(len(answers), 3)


class Short(unittest.TestCase):
    """What a voice that holds about half a minute needs."""

    def test_long_prose_is_cut_at_sentences(self):
        from bookpod.narrate import shorter

        plan = [("prose", "كلمة " * 30 + "كلمة. " + "كلمة " * 30 + "كلمة.", "paragraph"), ("verse", "آية " * 200, "verse")]
        got = shorter(plan, 200)
        self.assertEqual([k for k, *_ in got], ["prose", "prose", "verse"])
        self.assertEqual([p for *_, p in got], ["sentence", "paragraph", "verse"])
        self.assertEqual(" ".join(t for k, t, _ in got if k == "prose"), plan[0][1])

    def test_a_sentence_without_marks_is_still_cut(self):
        from bookpod.narrate import shorter

        got = shorter([("prose", "كلمة " * 100, "verse")], 100)
        self.assertTrue(all(len(t) <= 160 for _, t, _ in got))
        self.assertEqual(sum(len(t.split()) for _, t, _ in got), 100)

    def test_sound_after_the_last_word_is_caught(self):
        from bookpod.listen import stray

        wave = np.full(6 * RATE, 0.2, np.float32)
        self.assertTrue(stray(wave, [Word("كلمة", 0.1, 3.0)]))
        self.assertTrue(stray(wave, [Word("كلمة", 2.5, 5.8)]))
        self.assertFalse(stray(wave, [Word("كلمة", 0.3, 5.5)]))

    def test_a_tiny_heading_the_listener_mishears_is_kept(self):
        waves = narrate(["آية."], lambda t: np.full(RATE, 0.2, np.float32), lambda w: [Word("ايات", 0.1, 0.9)], tiny=25)
        self.assertEqual(len(waves), 1)

    def test_a_tiny_heading_with_invented_words_is_not(self):
        with self.assertRaises(NotRight):
            narrate(["آية."], lambda t: np.full(3 * RATE, 0.2, np.float32),
                    lambda w: heard("ايه ماريا درسي كانين"), tiny=25)

    def test_every_paragraph_is_cut_out_when_asked(self):
        calls = []

        def say(text):
            calls.append(text)
            return np.full(4 * RATE, 0.2, np.float32)

        whole = record(["هذا الكتاب ليس وعظا", "مجردا ولا دراسة نفسية"], say,
                       lambda w: heard("هذا الكتاب ليس وعظا مجردا ولا دراسة نفسية"), None,
                       Path(tempfile.mkdtemp()), apart=True)
        self.assertEqual(len(calls), 1)
        self.assertGreater(len(whole) / RATE, 5.3)  # two pauses between and after paragraphs


class Narrate(unittest.TestCase):
    def setUp(self):
        self.calls = 0

    def say(self, text):
        self.calls += 1
        return SAID(text)

    def test_a_bad_reading_is_said_again(self):
        answers = [heard(TEXT.replace("ليس", "ليس ماريا درسي كانين")), heard(TEXT)]
        self.assertEqual(len(narrate([TEXT], self.say, lambda w: answers.pop(0))), 1)
        self.assertEqual(self.calls, 2)

    def test_a_stubborn_reading_fails_without_its_text(self):
        with self.assertRaises(NotRight) as caught:
            narrate([TEXT], self.say, lambda w: heard("هذا"))
        self.assertNotIn("هذا", str(caught.exception))

    def test_a_passage_the_filter_stops_is_said_in_halves(self):
        from bookpod.narrate import Blocked

        asked = []

        def say(text):
            asked.append(len(text.split("\n\n")))
            if asked[-1] > 1:
                raise Blocked("SAFETY")
            return SAID(text)

        record([TEXT, TEXT + "!"], say, lambda w: heard(TEXT), None, Path(tempfile.mkdtemp()))
        self.assertEqual(asked, [2, 1, 1])

    def test_a_passage_stopped_for_good_is_not_asked_for_every_day(self):
        from bookpod.narrate import Blocked

        asked, folder = [], Path(tempfile.mkdtemp())

        def say(text):
            asked.append(1)
            raise Blocked("SAFETY")

        for _ in range(2):
            with self.assertRaises(Blocked):
                record([TEXT], say, lambda w: heard(TEXT), None, folder)
        self.assertEqual(len(asked), 1)

    def test_episodes_that_failed_before_wait_for_the_others(self):
        from bookpod.narrate import in_turn

        self.assertEqual(in_turn([1, 2, 3], {"1": 2, "3": 1}), [2, 3, 1])

    def test_prose_with_no_verse_between_needs_no_cut(self):
        # the listener runs the edge of the two paragraphs together
        ears = heard("هذا الكتاب ليس وعظا مجردا ولادراسة نفسية منفصلة")
        wave = record(["هذا الكتاب ليس وعظا مجردا ولا", "دراسة نفسية منفصلة"], self.say, lambda w: ears, None,
                      Path(tempfile.mkdtemp()))
        self.assertEqual(self.calls, 1)
        self.assertGreater(len(wave) / RATE, 5)

    def test_a_request_that_cannot_be_cut_is_said_in_halves(self):
        asked = []

        def say(text):
            asked.append(len(text.split("\n\n")))
            return SAID(text)

        def hear(wave):
            return heard("هذا الكتاب ليس وعظا مجردا ولادراسة نفسية منفصلة" if asked[-1] == 2 else
                         ["هذا الكتاب ليس وعظا مجردا ولا", "دراسة نفسية منفصلة"][asked.count(1) - 1])

        record(["هذا الكتاب ليس وعظا مجردا ولا ﴿الْحَمْدُ لِلَّهِ﴾ دراسة نفسية منفصلة"], say, hear,
               lambda t: np.full(RATE, 0.2, np.float32), Path(tempfile.mkdtemp()))
        self.assertEqual(asked, [2, 2, 1, 1])

    def test_verse_comes_from_the_reciter_and_pieces_are_kept(self):
        recited, folder = [], Path(tempfile.mkdtemp())

        def recite(text):
            recited.append(text)
            return np.full(RATE, 0.2, np.float32)

        for _ in range(2):
            record([f"{TEXT} ﴿الْحَمْدُ لِلَّهِ﴾"], self.say, lambda w: heard(TEXT), recite, folder)
        self.assertEqual(recited, ["الْحَمْدُ لِلَّهِ"] * 2)
        self.assertEqual(self.calls, 1)


if __name__ == "__main__":
    unittest.main()
