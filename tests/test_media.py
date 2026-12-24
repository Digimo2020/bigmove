"""Tests for Depot, the media library. Run with:  python -m unittest discover tests"""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import bigmove
import media


class MediaTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.src, self.lib = os.path.join(tmp.name, "in"), os.path.join(tmp.name, "lib")
        os.makedirs(self.src)

    def file(self, name, data=b"one"):
        path = os.path.join(self.src, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
        return path

    def names(self):
        return sorted(i["name"] for i in media.items(self.lib))

    def test_empty_library(self):
        self.assertEqual(media.items(self.lib), [])

    def test_adding_copies_and_keeps_the_original(self):
        a = self.file("a.JPG")
        self.assertEqual(media.add([a], self.lib), {"added": 1, "same": 0, "skipped": []})
        self.assertTrue(os.path.exists(a))
        item = media.items(self.lib)[0]
        self.assertEqual((item["name"], item["kind"], item["bytes"]), ("a.JPG", "picture", 3))

    def test_same_file_is_not_added_twice(self):
        a = self.file("a.jpg")
        media.add([a], self.lib)
        self.assertEqual(media.add([a], self.lib)["same"], 1)
        self.assertEqual(self.names(), ["a.jpg"])

    def test_same_name_other_content_keeps_both(self):
        media.add([self.file("a.jpg")], self.lib)
        other = self.file("b/a.jpg", b"two")
        self.assertEqual(media.add([other], self.lib)["added"], 1)
        self.assertEqual(media.add([other], self.lib)["same"], 1)      # found under its new name
        self.assertEqual(self.names(), ["a (2).jpg", "a.jpg"])

    def test_folder_gives_its_media_only(self):
        for n in ("x/1.png", "x/y/2.mp4", "x/3.mp3", "x/notes.txt", "x/._1.png"):
            self.file(n, n.encode())
        self.assertEqual(media.add([os.path.join(self.src, "x")], self.lib), {"added": 3, "same": 0, "skipped": []})
        self.assertEqual({i["kind"] for i in media.items(self.lib)}, {"picture", "video", "audio"})

    def test_other_files_are_named_and_the_rest_carries_on(self):
        r = media.add([self.file("a.exe"), os.path.join(self.src, "gone.png"), self.file("b.png")], self.lib)
        self.assertEqual((r["added"], [s["name"] for s in r["skipped"]]), (1, ["a.exe", "gone.png"]))

    def test_failed_copy_leaves_nothing_behind(self):
        a = self.file("a.jpg")

        def half(src, dst):
            with open(dst, "wb") as f:
                f.write(b"o")
            raise OSError(28, "No space left on device")
        with mock.patch.object(media.shutil, "copy2", side_effect=half):
            r = media.add([a], self.lib)
        self.assertEqual(r["skipped"], [{"name": "a.jpg", "why": "No space left on device"}])
        self.assertEqual(os.listdir(self.lib), [])

    def test_window_calls(self):
        from PIL import Image
        pic = os.path.join(self.src, "p.png")
        Image.new("RGB", (40, 30), "red").save(pic)
        api = bigmove.Api()
        with mock.patch.object(media, "folder", return_value=self.lib):
            self.assertEqual(api.media_add([pic])["added"], 1)
            path = api.media_list()["items"][0]["path"]
        self.assertTrue(api.media_thumb(path).startswith("data:image/jpeg"))
        self.assertIsNone(api.media_thumb(self.file("broken.png")))


if __name__ == "__main__":
    unittest.main()
