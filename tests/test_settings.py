import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import capture   # noqa: E402
import settings  # noqa: E402


class SettingsTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.file = os.path.join(self.dir.name, "sub", "settings.json")

    def tearDown(self):
        self.dir.cleanup()

    def test_defaults_when_no_file(self):
        s = settings.load(self.file)
        self.assertIsNone(s["capture_folder"])
        self.assertTrue(s["capture_clipboard"])
        self.assertTrue(s["capture_notes"])
        self.assertTrue(s["start_with_windows"])

    def test_save_keeps_other_values(self):
        settings.save({"capture_folder": "X:/pics"}, self.file)
        settings.save({"start_with_windows": False}, self.file)
        s = settings.load(self.file)
        self.assertEqual(s["capture_folder"], "X:/pics")
        self.assertFalse(s["start_with_windows"])
        self.assertFalse(os.path.exists(self.file + ".new"))

    def test_unknown_keys_and_broken_file_ignored(self):
        settings.save({"nonsense": 1}, self.file)
        self.assertNotIn("nonsense", settings.load(self.file))
        with open(self.file, "w") as f:
            f.write("{not json")
        self.assertTrue(settings.load(self.file)["capture_clipboard"])


class RecentTest(unittest.TestCase):
    def test_newest_first_with_thumbnail(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            for i, name in enumerate(["a.png", "b.png", "c.png"]):
                p = os.path.join(d, name)
                Image.new("RGB", (800, 400), (i * 80, 10, 10)).save(p)
                os.utime(p, (1000 + i, 1000 + i))
            open(os.path.join(d, "notes.txt"), "w").close()
            items = capture.recent(d, 2)
            self.assertEqual([x["name"] for x in items], ["c.png", "b.png"])
            t = capture.thumbnail(items[0]["path"], 160)
            self.assertTrue(t.startswith("data:image/jpeg;base64,"))

    def test_missing_folder_gives_empty_list(self):
        self.assertEqual(capture.recent(os.path.join(tempfile.gettempdir(), "no-such-folder-xyz")), [])


if __name__ == "__main__":
    unittest.main()
