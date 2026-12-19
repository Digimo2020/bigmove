"""Tests for the tray wording and picture. Run with:  python -m unittest discover tests"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tray


def snap(**kw):
    s = {"state": "running", "mode": "copy", "total_bytes": 1000, "done_bytes": 420,
         "left": 200, "questions": []}
    s.update(kw)
    return s


class DescribeTest(unittest.TestCase):
    def test_shows_percent_and_time_left(self):
        self.assertEqual(tray.describe(snap()), "BigMove · Copying 42% · about 3 min 20 s left")

    def test_says_when_it_cannot_estimate_yet(self):
        self.assertIn("estimating time left", tray.describe(snap(left=None)))

    def test_says_files_need_an_answer(self):
        one = tray.describe(snap(questions=[{"id": 1}]))
        self.assertIn("1 file needs your answer", one)
        two = tray.describe(snap(state="waiting", left=0, questions=[{"id": 1}, {"id": 2}]))
        self.assertIn("waiting for you", two)
        self.assertIn("2 files need your answer", two)

    def test_end_states_and_length(self):
        self.assertEqual(tray.describe(snap(state="done", mode="move")), "BigMove · All moved")
        self.assertEqual(tray.describe(None), "BigMove")
        long = tray.describe(snap(questions=[{"id": i} for i in range(10 ** 6)], left=10 ** 9))
        self.assertLessEqual(len(long), 127)

    def test_duration_words(self):
        self.assertEqual([tray.duration(x) for x in (4, 60, 125, 3720)], ["4 s", "1 min", "2 min 5 s", "1 h 2 min"])


class DrawTest(unittest.TestCase):
    def test_draws_every_look(self):
        try:
            import PIL  # noqa: F401
        except ImportError:
            self.skipTest("Pillow is only installed on Windows")
        for args in [(), (0,), (55, "ask"), (100, "bad")]:
            img = tray.draw(*args)
            self.assertEqual(img.size, (64, 64))


if __name__ == "__main__":
    unittest.main()
