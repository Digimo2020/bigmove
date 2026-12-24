import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import annotate  # noqa: E402


class AnnotateTest(unittest.TestCase):
    def test_norm_rect_any_order(self):
        self.assertEqual(annotate.norm_rect((50, 60), (10, 20)), (10, 20, 50, 60))

    def test_constrain_line_snaps_to_45(self):
        x, y = annotate.constrain("line", (0, 0), (100, 8))        # nearly flat
        self.assertAlmostEqual(y, 0, places=6)
        self.assertAlmostEqual(x, math.hypot(100, 8), places=6)
        x, y = annotate.constrain("arrow", (0, 0), (50, 60))        # near 45 degrees
        self.assertAlmostEqual(x, y, places=6)

    def test_constrain_box_is_square(self):
        self.assertEqual(annotate.constrain("box", (10, 10), (110, 40)), (110, 110))
        self.assertEqual(annotate.constrain("circle", (10, 10), (-30, 20)), (-30, 50))

    def test_long_enough(self):
        self.assertTrue(annotate.long_enough("dot", (1, 1), (1, 1)))
        self.assertTrue(annotate.long_enough("text", (1, 1), (1, 1)))
        self.assertFalse(annotate.long_enough("arrow", (1, 1), (3, 2)))
        self.assertTrue(annotate.long_enough("box", (1, 1), (20, 2)))

    def test_arrow_head(self):
        h = annotate.arrow_head((0, 0), (100, 0), head_len=20, half_w=9)
        self.assertEqual(h["tip"], (100, 0))
        self.assertEqual(h["base"], (80, 0))
        self.assertEqual(sorted([round(h["left"][1]), round(h["right"][1])]), [-9, 9])
        short = annotate.arrow_head((0, 0), (10, 0), head_len=20)
        self.assertEqual(short["base"], (0, 0))                      # head shrinks to fit

    def test_text_color(self):
        self.assertEqual(annotate.text_color((255, 255, 255)), (17, 18, 20))
        self.assertEqual(annotate.text_color((239, 68, 68)), (255, 255, 255))

    def test_callout_above_by_default(self):
        c = annotate.callout_layout((200, 200), 80, 20, (0, 0, 400, 300))
        x, y, w, h = c["rect"]
        self.assertFalse(c["below"])
        self.assertLess(y + h, 200)
        self.assertEqual(c["tail"][1], (200, 200))
        self.assertAlmostEqual(c["tail"][0][1], y + h)               # tail starts on the bottom edge

    def test_callout_flips_below_near_top(self):
        c = annotate.callout_layout((100, 20), 80, 20, (0, 0, 400, 300))
        x, y, w, h = c["rect"]
        self.assertTrue(c["below"])
        self.assertGreater(y, 20)
        self.assertAlmostEqual(c["tail"][0][1], y)                   # tail starts on the top edge

    def test_callout_stays_inside_picture(self):
        clip = (0, 0, 300, 200)
        for anchor in [(295, 100), (5, 100), (150, 5), (150, 195)]:
            x, y, w, h = annotate.callout_layout(anchor, 90, 22, clip)["rect"]
            self.assertGreaterEqual(x, 0)
            self.assertGreaterEqual(y, 0)
            self.assertLessEqual(x + w, 300)
            self.assertLessEqual(y + h, 200)

    def test_shape_bounds_cover_the_shape(self):
        l, t, r, b = annotate.shape_bounds({"p0": (50, 60), "p1": (10, 20)})
        self.assertLess(l, 10)
        self.assertLess(t, 20)
        self.assertGreater(r, 50)
        self.assertGreater(b, 60)


class MoveNoteTest(unittest.TestCase):
    BOX = (0, 0, 300, 200)

    def test_each_kind_can_be_grabbed(self):
        line = {"kind": "line", "p0": (10, 10), "p1": (110, 110)}
        self.assertTrue(annotate.hit_shape(line, (60, 65)))
        self.assertFalse(annotate.hit_shape(line, (100, 20)))
        box = {"kind": "box", "p0": (110, 90), "p1": (50, 50)}
        self.assertTrue(annotate.hit_shape(box, (80, 70)))
        self.assertFalse(annotate.hit_shape(box, (150, 70)))
        self.assertTrue(annotate.hit_shape({"kind": "dot", "p0": (30, 30)}, (36, 30)))
        text = {"kind": "text", "p0": (100, 100)}
        self.assertTrue(annotate.hit_shape(text, (120, 70), bubble=(82, 56, 80, 30)))
        self.assertFalse(annotate.hit_shape(text, (250, 70), bubble=(82, 56, 80, 30)))

    def test_a_moved_note_keeps_its_shape_and_stays_in_the_picture(self):
        s = {"kind": "arrow", "p0": (100, 50), "p1": (60, 90)}
        self.assertEqual(annotate.move_shape(s, 10, 5, self.BOX)["p1"], (70, 95))
        far = annotate.move_shape(s, 999, -999, self.BOX)
        self.assertEqual((far["p0"], far["p1"]), ((300, 0), (260, 40)))
        self.assertEqual(s["p0"], (100, 50))                       # the original is kept for Undo


if __name__ == "__main__":
    unittest.main()
