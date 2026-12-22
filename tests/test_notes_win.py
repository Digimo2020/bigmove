"""The notes drawing on Windows: the same Painter that draws the preview draws the final picture."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@unittest.skipUnless(sys.platform == "win32", "the notes screen is Windows only")
class PainterTest(unittest.TestCase):
    def render(self, shapes, size=(200, 120), clip=(0, 0, 200, 120)):
        import area_win
        from System.Drawing import Bitmap, Color, Graphics
        from System.Drawing.Imaging import PixelFormat
        painter = area_win.Painter()
        bmp = Bitmap(size[0], size[1], PixelFormat.Format32bppArgb)
        g = Graphics.FromImage(bmp)
        g.Clear(Color.Transparent)
        painter.prepare(g)
        for s in shapes:
            painter.draw(g, s, clip)
        g.Dispose()
        img = area_win.bitmap_to_pil(bmp)
        bmp.Dispose()
        painter.free()
        return img

    def test_box_outline_is_drawn_and_inside_stays_clear(self):
        img = self.render([{"kind": "box", "color": (239, 68, 68), "p0": (20, 20), "p1": (120, 90)}])
        self.assertEqual(img.getpixel((70, 20))[:3], (239, 68, 68))     # on the top edge
        self.assertEqual(img.getpixel((70, 20))[3], 255)
        self.assertEqual(img.getpixel((70, 55))[3], 0)                  # inside: see-through
        self.assertEqual(img.getpixel((5, 5))[3], 0)                    # outside: see-through

    def test_dot_circle_line_arrow_leave_marks(self):
        shapes = [
            {"kind": "dot", "color": (0, 198, 165), "p0": (30, 30)},
            {"kind": "circle", "color": (59, 130, 246), "p0": (60, 10), "p1": (120, 70)},
            {"kind": "line", "color": (255, 183, 3), "p0": (10, 100), "p1": (100, 100)},
            {"kind": "arrow", "color": (239, 68, 68), "p0": (120, 110), "p1": (190, 80)},
        ]
        img = self.render(shapes)
        self.assertEqual(img.getpixel((30, 30))[:3], (0, 198, 165))
        self.assertEqual(img.getpixel((90, 10))[3], 255)                # top of the circle
        self.assertEqual(img.getpixel((50, 100))[:3], (255, 183, 3))
        self.assertGreater(img.getpixel((188, 81))[3], 0)               # near the arrow tip

    def test_text_note_is_a_filled_bubble_with_a_tail(self):
        s = {"kind": "text", "color": (239, 68, 68), "p0": (100, 90), "p1": (100, 90), "text": "Hi"}
        img = self.render([s])
        opaque = [(x, y) for y in range(120) for x in range(200) if img.getpixel((x, y))[3] == 255]
        self.assertGreater(len(opaque), 600)
        ys = [y for _, y in opaque]
        self.assertLess(max(ys), 92)                                    # bubble sits above the clicked spot
        self.assertGreater(max(ys), 84)                                 # and its tail reaches down to it

    def test_empty_text_note_draws_nothing(self):
        img = self.render([{"kind": "text", "color": (1, 2, 3), "p0": (50, 50), "text": ""}])
        self.assertEqual(img.getbbox() and img.getchannel("A").getbbox(), None)


if __name__ == "__main__":
    unittest.main()
