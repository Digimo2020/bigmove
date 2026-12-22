"""The whole-folder convert calls of the app (no window needed)."""
import os
import sys
import tempfile
import unittest

from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    import bigmove
except ImportError:                                  # the window library is not installed here
    bigmove = None


@unittest.skipIf(bigmove is None, "needs pywebview")
class BatchApiTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = os.path.join(self.tmp.name, "Trip")
        os.makedirs(os.path.join(self.folder, "day2"))
        Image.new("RGB", (400, 200), (10, 120, 200)).save(os.path.join(self.folder, "a.png"))
        Image.new("RGB", (100, 300), (200, 20, 20)).save(os.path.join(self.folder, "day2", "b.jpg"))
        with open(os.path.join(self.folder, "readme.txt"), "w") as f:
            f.write("hello")
        self.api = bigmove.Api()

    def tearDown(self):
        self.tmp.cleanup()

    def wait_done(self):
        self.api.batch.wait(30)
        return self.api.batch_status()

    def test_folder_info(self):
        r = self.api.batch_folder(self.folder)
        self.assertEqual((r["name"], r["pictures"], r["other"], r["folders"]), ("Trip", 2, 1, 1))
        self.assertTrue(r["bytes_text"])

    def test_folder_info_without_subfolders(self):
        self.assertEqual(self.api.batch_folder(self.folder, False)["pictures"], 1)

    def test_not_a_folder(self):
        self.assertIn("error", self.api.batch_folder(os.path.join(self.tmp.name, "nope")))

    def test_convert_keeps_ratio_and_reports_texts(self):
        r = self.api.batch_start(self.folder, {"format": "webp", "size": {"mode": "fit", "w": 100, "h": 100}})
        self.assertTrue(r["ok"], r)
        st = self.wait_done()
        self.assertEqual((st["state"], st["ok"], st["failed"]), ("done", 2, 0))
        self.assertTrue(st["bytes_in_text"] and st["bytes_out_text"] and st["elapsed_text"])
        with Image.open(os.path.join(r["out_folder"], "a.webp")) as im:
            self.assertEqual(im.size, (100, 50))
        with Image.open(os.path.join(r["out_folder"], "day2", "b.webp")) as im:
            self.assertEqual(im.size, (33, 100))
        self.assertTrue(os.path.isfile(os.path.join(self.folder, "a.png")))      # original is still there

    def test_errors_are_plain_messages(self):
        r = self.api.batch_start(self.folder, {"size": {"mode": "fit"}})
        self.assertIn("width", r["error"])
        r = self.api.batch_start(os.path.join(self.tmp.name, "nope"), {})
        self.assertIn("error", r)


if __name__ == "__main__":
    unittest.main()
