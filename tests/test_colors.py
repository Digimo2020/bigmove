import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import colors  # noqa: E402


class ColorsTest(unittest.TestCase):
    def test_parse_many_ways(self):
        for text in ("#0B8F7F", "0b8f7f", "rgb(11, 143, 127)", "11 143 127", " #0b8f7f "):
            self.assertEqual(colors.parse(text), (11, 143, 127), text)
        self.assertEqual(colors.parse("#abc"), (0xAA, 0xBB, 0xCC))
        self.assertEqual(colors.parse("teal"), (0, 128, 128))
        for bad in ("", "#12345", "rgb(300, 0, 0)", "hello"):
            self.assertIsNone(colors.parse(bad), bad)

    def test_formats(self):
        self.assertEqual(colors.to_hex((11, 143, 127)), "#0B8F7F")
        self.assertEqual(colors.to_hsl((255, 0, 0)), (0, 100, 50))
        self.assertEqual(colors.to_cmyk((0, 0, 0)), (0, 0, 0, 100))
        self.assertEqual(colors.to_cmyk((255, 0, 0)), (0, 100, 100, 0))
        self.assertEqual(colors.from_hsl(120, 100, 50), (0, 255, 0))

    def test_contrast(self):
        self.assertAlmostEqual(colors.contrast((0, 0, 0), (255, 255, 255)), 21, places=1)
        self.assertAlmostEqual(colors.contrast((10, 10, 10), (10, 10, 10)), 1)

    def test_nearest_name(self):
        self.assertEqual(colors.nearest_name((255, 0, 0)), ("Red", True))
        name, exact = colors.nearest_name((250, 5, 3))
        self.assertEqual((name, exact), ("Red", False))
        self.assertEqual(colors.spaced("DarkSlateGray"), "Dark slate gray")

    def test_matches(self):
        m = colors.matches((255, 0, 0))
        self.assertEqual(m["complementary"], ["#FF0000", "#00FFFF"])
        self.assertEqual(len(m["shades"]), 7)
        self.assertEqual(m["shades"][3], "#FF0000")

    def test_describe(self):
        d = colors.describe((255, 255, 255))
        self.assertEqual(d["hex"], "#FFFFFF")
        self.assertEqual(d["text_color"], "#000000")
        self.assertEqual(d["name"], "White")
        self.assertEqual([f["label"] for f in d["formats"]], ["HEX", "RGB", "HSL", "HSV", "CMYK"])


if __name__ == "__main__":
    unittest.main()
