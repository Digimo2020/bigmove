"""Tests for screen capture. Run with:  python -m unittest discover tests

Two tests touch the real screen or clipboard, so they only run when asked:
  DIGIMO_TEST_SCREEN=1     takes a real picture of the screen
  DIGIMO_TEST_CLIPBOARD=1  puts a small test picture on the clipboard (replaces what is there)
"""
import os
import sys
import tempfile
import unittest
from datetime import datetime
from unittest import mock

from PIL import Image, ImageGrab

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import capture

WHEN = datetime(2026, 12, 22, 10, 41, 5)


def sample(w=64, h=40):
    img = Image.new("RGB", (w, h), (0, 198, 165))
    img.putpixel((3, 5), (17, 18, 20))
    return img


class CaptureTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = os.path.join(self.tmp.name, "Captures")

    def tearDown(self):
        self.tmp.cleanup()

    def test_name_has_date_and_time(self):
        self.assertEqual(os.path.basename(capture.new_file_name(self.tmp.name, WHEN)),
                         "Capture 2026-12-22 10-41-05.png")

    def test_same_second_keeps_both(self):
        a = capture.save(sample(), self.dir, WHEN)
        b = capture.save(sample(), self.dir, WHEN)
        c = capture.save(sample(), self.dir, WHEN)
        self.assertEqual([os.path.basename(p) for p in (a, b, c)],
                         ["Capture 2026-12-22 10-41-05.png", "Capture 2026-12-22 10-41-05 (2).png",
                          "Capture 2026-12-22 10-41-05 (3).png"])

    def test_save_makes_folder_and_exact_png(self):
        img = sample()
        path = capture.save(img, self.dir, WHEN)
        self.assertTrue(os.path.isdir(self.dir))
        with Image.open(path) as back:
            self.assertEqual(back.format, "PNG")
            self.assertEqual(back.size, img.size)
            self.assertEqual(back.convert("RGB").tobytes(), img.tobytes())

    def test_default_folder_is_in_pictures(self):
        self.assertEqual(os.path.basename(capture.default_folder()), "Digimo Toolbox Captures")
        self.assertTrue(os.path.isabs(capture.default_folder()))

    def test_full_job_saves_and_copies(self):
        img = sample(120, 80)
        with mock.patch.object(capture, "grab_full_screen", return_value=img), \
                mock.patch.object(capture, "copy_to_clipboard") as copy:
            r = capture.capture_full_screen(self.dir)
        self.assertTrue(os.path.isfile(r["path"]))
        self.assertEqual((r["width"], r["height"], r["copied"], r["error"]), (120, 80, True, None))
        copy.assert_called_once()

    def test_busy_clipboard_still_keeps_the_file(self):
        with mock.patch.object(capture, "grab_full_screen", return_value=sample()), \
                mock.patch.object(capture, "copy_to_clipboard", side_effect=OSError("busy")):
            r = capture.capture_full_screen(self.dir)
        self.assertTrue(os.path.isfile(r["path"]))
        self.assertFalse(r["copied"])
        self.assertIn("busy", r["error"])

    def test_no_clipboard_when_not_wanted(self):
        with mock.patch.object(capture, "grab_full_screen", return_value=sample()), \
                mock.patch.object(capture, "copy_to_clipboard") as copy:
            r = capture.capture_full_screen(self.dir, clipboard=False)
        copy.assert_not_called()
        self.assertFalse(r["copied"])

    def test_area_saves_only_the_box(self):
        img = Image.new("RGB", (100, 60), (255, 255, 255))
        img.putpixel((20, 10), (17, 18, 20))                  # the top-left pixel of the box
        with mock.patch.object(capture, "grab_full_screen", return_value=img), \
                mock.patch.object(capture, "copy_to_clipboard") as copy:
            r = capture.capture_area(self.dir, select=lambda shot: (20, 10, 50, 40))
        self.assertEqual((r["width"], r["height"], r["copied"], r["cancelled"]), (30, 30, True, False))
        with Image.open(r["path"]) as back:
            self.assertEqual(back.size, (30, 30))
            self.assertEqual(back.convert("RGB").getpixel((0, 0)), (17, 18, 20))
        copy.assert_called_once()

    def test_area_with_notes_draws_them_on_the_saved_picture(self):
        shot = Image.new("RGB", (100, 60), (255, 255, 255))
        overlay = Image.new("RGBA", (30, 30), (0, 0, 0, 0))
        overlay.putpixel((5, 5), (239, 68, 68, 255))           # one solid red note pixel
        overlay.putpixel((6, 5), (239, 68, 68, 128))           # one half see-through
        with mock.patch.object(capture, "grab_full_screen", return_value=shot), \
                mock.patch.object(capture, "copy_to_clipboard") as copy:
            r = capture.capture_area(self.dir, select=lambda s: {"box": (20, 10, 50, 40), "overlay": overlay})
        with Image.open(r["path"]) as back:
            back = back.convert("RGB")
            self.assertEqual(back.size, (30, 30))
            self.assertEqual(back.getpixel((5, 5)), (239, 68, 68))
            self.assertEqual(back.getpixel((0, 0)), (255, 255, 255))      # untouched
            r_, g_, b_ = back.getpixel((6, 5))
            self.assertTrue(r_ > 240 and 140 < g_ < 180)                   # blended, not replaced
        copy.assert_called_once()

    def test_area_with_notes_but_none_drawn(self):
        shot = Image.new("RGB", (100, 60), (1, 2, 3))
        with mock.patch.object(capture, "grab_full_screen", return_value=shot), \
                mock.patch.object(capture, "copy_to_clipboard"):
            r = capture.capture_area(self.dir, select=lambda s: {"box": (0, 0, 10, 10), "overlay": None})
        with Image.open(r["path"]) as back:
            self.assertEqual(back.convert("RGB").getpixel((3, 3)), (1, 2, 3))

    def test_add_notes_handles_a_different_size(self):
        pic = Image.new("RGB", (20, 20), (0, 0, 0))
        big = Image.new("RGBA", (40, 40), (255, 0, 0, 255))
        self.assertEqual(capture.add_notes(pic, big).size, (20, 20))
        self.assertIs(capture.add_notes(pic, None), pic)

    def test_area_cancel_saves_nothing(self):
        with mock.patch.object(capture, "grab_full_screen", return_value=sample()), \
                mock.patch.object(capture, "copy_to_clipboard") as copy:
            r = capture.capture_area(self.dir, select=lambda shot: None)
        self.assertTrue(r["cancelled"])
        self.assertIsNone(r["path"])
        self.assertFalse(os.path.isdir(self.dir))
        copy.assert_not_called()

    def test_crop_stays_inside_the_picture(self):
        part = capture.crop(sample(64, 40), (-10, -5, 500, 300))
        self.assertEqual(part.size, (64, 40))
        with self.assertRaises(ValueError):
            capture.crop(sample(), (10, 10, 10, 30))

    @unittest.skipUnless(sys.platform == "win32", "the select screen is Windows only")
    def test_select_screen_box_from_any_corner(self):
        import area_win
        self.assertEqual(area_win.box_from_points(50, 40, 10, 5), (10, 5, 50, 40))
        self.assertEqual(area_win.box_from_points(10, 40, 50, 5), (10, 5, 50, 40))

    @unittest.skipUnless(os.environ.get("DIGIMO_TEST_SCREEN"), "set DIGIMO_TEST_SCREEN=1 to grab the real screen")
    def test_real_screen(self):
        img = capture.grab_full_screen()
        self.assertGreater(img.width, 300)
        self.assertGreater(img.height, 200)

    @unittest.skipUnless(sys.platform == "win32" and os.environ.get("DIGIMO_TEST_CLIPBOARD"),
                         "set DIGIMO_TEST_CLIPBOARD=1 on Windows to use the real clipboard")
    def test_real_clipboard_windows(self):
        img = sample(50, 30)
        capture.copy_to_clipboard(img)
        back = ImageGrab.grabclipboard()
        self.assertIsNotNone(back)
        self.assertEqual(back.size, img.size)
        self.assertEqual(back.convert("RGB").getpixel((3, 5)), (17, 18, 20))


if __name__ == "__main__":
    unittest.main()
