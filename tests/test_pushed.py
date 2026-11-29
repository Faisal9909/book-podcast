import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from bookpod.__main__ import BOOKS_BRANCH, MUSHAF, load_mushaf, pushed


def git(where, *args):
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
    subprocess.run(["git", "-C", str(where), *args], check=True, capture_output=True, env=env)


class Pushed(unittest.TestCase):
    def setUp(self):
        top = Path(tempfile.mkdtemp())
        remote, self.data = top / "remote.git", top / "data"
        subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
        subprocess.run(["git", "init", "-q", "-b", BOOKS_BRANCH, str(self.data)], check=True)
        git(self.data, "remote", "add", "origin", str(remote))
        self.commit("a")
        git(self.data, "push", "-q", "origin", BOOKS_BRANCH)

    def commit(self, name):
        (self.data / name).write_text(name)
        git(self.data, "add", "-A")
        git(self.data, "commit", "-q", "-m", name)

    def test_branch_name(self):
        self.assertEqual(BOOKS_BRANCH, "books")

    def test_everything_on_the_books_branch(self):
        self.assertTrue(pushed(self.data))

    def test_commit_not_pushed(self):
        self.commit("b")
        self.assertFalse(pushed(self.data))

    def test_file_not_committed(self):
        (self.data / "c").write_text("c")
        self.assertFalse(pushed(self.data))


class WholeMushaf(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mushaf = load_mushaf()

    def test_file_is_there_and_whole(self):
        self.assertTrue(MUSHAF.exists())
        self.assertEqual(len(set(self.mushaf.refs)), 6236)

    def test_known_verses(self):
        self.assertIn((2, 255), self.mushaf.find("الله لا إله إلا هو الحي القيوم لا تأخذه سنة ولا نوم"))
        self.assertIn((114, 6), self.mushaf.find("الذي يوسوس في صدور الناس من الجنة والناس"))

    def test_altered_verse(self):
        self.assertEqual(self.mushaf.find("الله لا إله إلا هو الحي القيوم لا تأخذه غفلة ولا نوم"), [])

    def test_modern_spelling_of_a_call(self):
        self.assertTrue(self.mushaf.find("يا أيها الذين آمنوا كتب عليكم الصيام"))

    def test_ordinary_prose_is_not_a_verse(self):
        self.assertFalse(self.mushaf.unmarked("قال المؤلف رحمه الله تعالى في كتابه عن هذه المسألة وأدلتها"))


if __name__ == "__main__":
    unittest.main()
