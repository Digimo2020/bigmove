"""The Image tool calls of the app (no window needed)."""
import os
import sys
import tempfile
import unittest
from unittest import mock

from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    import bigmove
except ImportError:                                  # the window library is not installed here
    bigmove = None


@unittest.skipIf(bigmove is None, "needs pywebview")
class ImageApiTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "holiday.png")
        img = Image.new("RGB", (200, 100), (10, 120, 200))
        img.putpixel((60, 30), (255, 0, 0))
        img.save(self.path)
        self.api = bigmove.Api()

    def tearDown(self):
        self.tmp.cleanup()

    def test_open_reports_the_picture(self):
        r = self.api.image_open(self.path)
        self.assertEqual((r["width"], r["height"], r["format"], r["name"]), (200, 100, "PNG", "holiday.png"))
        self.assertTrue(r["preview"].startswith("data:image/"))
        self.assertFalse(r["pasted"])

    def test_open_refuses_other_files(self):
        txt = os.path.join(self.tmp.name, "a.txt")
        open(txt, "w").write("hi")
        self.assertIn("error", self.api.image_open(txt))
        self.assertIn("error", self.api.image_open(os.path.join(self.tmp.name, "missing.png")))
        self.assertIn("error", self.api.image_save({}))                     # nothing open yet

    def test_save_makes_a_new_file_next_to_the_original(self):
        self.api.image_open(self.path)
        opts = {"crop": [50, 20, 150, 70], "resize": {"mode": "percent", "percent": 50}, "format": "jpg", "quality": 85}
        est = self.api.image_estimate(opts)
        self.assertEqual((est["width"], est["height"]), (50, 25))
        self.assertGreater(est["bytes"], 0)
        r = self.api.image_save(opts)
        self.assertEqual(r["name"], "holiday-edited.jpg")
        self.assertTrue(r["next_to_original"])
        with Image.open(r["path"]) as back:
            self.assertEqual((back.format, back.size), ("JPEG", (50, 25)))
        again = self.api.image_save(opts)
        self.assertEqual(again["name"], "holiday-edited (2).jpg")           # never overwrites
        with Image.open(self.path) as orig:
            self.assertEqual(orig.size, (200, 100))                          # the original is untouched

    def test_copy_gives_the_edited_picture_to_the_clipboard(self):
        self.api.image_open(self.path)
        with mock.patch.object(bigmove.capture, "copy_to_clipboard") as copy:
            r = self.api.image_copy({"crop": [0, 0, 100, 100]})
        self.assertTrue(r["ok"])
        self.assertEqual(copy.call_args[0][0].size, (100, 100))

    def test_bad_values_give_an_error_not_a_crash(self):
        self.api.image_open(self.path)
        self.assertIn("error", self.api.image_save({"resize": {"mode": "size", "w": 99999, "h": 5, "keep": False}}))
        self.assertIn("error", self.api.image_estimate({"crop": [10, 10, 10, 60]}))


if __name__ == "__main__":
    unittest.main()
