import unittest

from bookpod.sounds import changes, sounds


def asked(word):
    return {what for what, _ in changes(sounds(word)[0])}


class Sounds(unittest.TestCase):
    def test_uww_and_uuw_are_one_sound(self):
        for word in ("قُوَّةٌ", "خُوِّفُوا", "عُلُوِّ"):
            self.assertFalse({"ww>w"} & asked(word), word)
        self.assertNotIn("u>uu", asked("قُوَّةٌ"))
        self.assertIn("a>i", asked("قُوَّةٌ"))

    def test_other_doublings_are_still_asked_about(self):
        self.assertIn("ww>w", asked("أَوَّلَ"))
        self.assertIn("kk>k", asked("رُكَّابَ"))

    def test_the_waw_of_ulaika_is_not_said(self):
        self.assertNotIn("uu>u", asked("أُولَئِكَ"))
        self.assertIn("uu>u", asked("رَسُولُ"))


if __name__ == "__main__":
    unittest.main()
