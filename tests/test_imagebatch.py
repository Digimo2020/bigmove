import os
import sys
import tempfile
import unittest

from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import imagebatch  # noqa: E402
import imagetool  # noqa: E402


def make(path, size=(200, 100), fmt=None, mode="RGB"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    color = (10, 120, 200) if mode == "RGB" else (10, 120, 200, 128)
    Image.new(mode, size, color).save(path, fmt)
    return path


def read_size(path):
    with Image.open(path) as im:
        return im.size


class FitSizeTest(unittest.TestCase):
    def test_wide_picture_in_a_box(self):
        self.assertEqual(imagebatch.fit_size((4000, 2000), 1000, 1000), (1000, 500))

    def test_tall_picture_in_a_box(self):
        self.assertEqual(imagebatch.fit_size((2000, 4000), 1000, 1000), (500, 1000))

    def test_ratio_is_kept_for_odd_shapes(self):
        w, h = imagebatch.fit_size((3000, 2000), 1920, 1080)
        self.assertEqual((w, h), (1620, 1080))
        self.assertAlmostEqual(w / h, 3000 / 2000, places=2)

    def test_one_side_only(self):
        self.assertEqual(imagebatch.fit_size((4000, 2000), 800, None), (800, 400))
        self.assertEqual(imagebatch.fit_size((4000, 2000), None, 500), (1000, 500))

    def test_small_picture_not_enlarged_by_default(self):
        self.assertEqual(imagebatch.fit_size((300, 200), 1920, 1080), (300, 200))

    def test_small_picture_enlarged_when_allowed(self):
        self.assertEqual(imagebatch.fit_size((300, 200), 600, 600, no_enlarge=False), (600, 400))

    def test_never_zero(self):
        w, h = imagebatch.fit_size((10000, 2), 100, 100)
        self.assertGreaterEqual(h, 1)
        self.assertEqual(w, 100)

    def test_no_box_means_no_change(self):
        self.assertEqual(imagebatch.fit_size((300, 200), None, None), (300, 200))


class OptionsTest(unittest.TestCase):
    def test_defaults(self):
        o = imagebatch.clean_options({})
        self.assertEqual((o["format"], o["quality"], o["subfolders"]), ("png", 90, True))
        self.assertEqual(o["size"], {"mode": "keep"})

    def test_fit_needs_a_side(self):
        with self.assertRaises(ValueError):
            imagebatch.clean_options({"size": {"mode": "fit"}})
        with self.assertRaises(ValueError):
            imagebatch.clean_options({"size": {"mode": "fit", "w": "", "h": 0}})

    def test_fit_ok_and_texts_become_numbers(self):
        o = imagebatch.clean_options({"format": "webp", "quality": "70",
                                      "size": {"mode": "fit", "w": "1600", "h": ""}})
        self.assertEqual(o["quality"], 70)
        self.assertEqual(o["size"], {"mode": "fit", "w": 1600, "h": None, "no_enlarge": True})

    def test_bad_format_and_mode(self):
        with self.assertRaises(ValueError):
            imagebatch.clean_options({"format": "gif"})
        with self.assertRaises(ValueError):
            imagebatch.clean_options({"size": {"mode": "stretch", "w": 5, "h": 5}})

    def test_too_big(self):
        with self.assertRaises(ValueError):
            imagebatch.clean_options({"size": {"mode": "fit", "w": imagetool.MAX_SIDE + 1}})

    def test_quality_is_kept_in_range(self):
        self.assertEqual(imagebatch.clean_options({"quality": 500})["quality"], 100)
        self.assertEqual(imagebatch.clean_options({"quality": "abc"})["quality"], 90)


class FolderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.tmp.name, "Holiday")
        make(os.path.join(self.root, "a.png"), (400, 200), "PNG")
        make(os.path.join(self.root, "b.jpg"), (100, 300), "JPEG")
        make(os.path.join(self.root, "sub", "c.bmp"), (50, 50), "BMP")
        make(os.path.join(self.root, "sub", "deep", "d.webp"), (640, 480), "WEBP")
        with open(os.path.join(self.root, "notes.txt"), "w") as f:
            f.write("not a picture")
        with open(os.path.join(self.root, "broken.png"), "wb") as f:
            f.write(b"this is not a png at all")

    def tearDown(self):
        self.tmp.cleanup()

    def run_batch(self, opts, **kw):
        b = imagebatch.Batch()
        info = b.start(self.root, opts, **kw)
        b.wait()
        return b, info, b.status()

    def test_scan_finds_mixed_pictures_and_counts_the_rest(self):
        s = imagebatch.scan(self.root)
        names = sorted(rel for _full, rel in s["pictures"])
        self.assertEqual(names, sorted(["a.png", "b.jpg", "broken.png",
                                        os.path.join("sub", "c.bmp"),
                                        os.path.join("sub", "deep", "d.webp")]))
        self.assertEqual(s["other"], 1)
        self.assertEqual(s["folders"], 2)
        self.assertGreater(s["bytes"], 0)

    def test_scan_without_subfolders(self):
        s = imagebatch.scan(self.root, subfolders=False)
        self.assertEqual(sorted(rel for _f, rel in s["pictures"]), ["a.png", "b.jpg", "broken.png"])

    def test_keep_size_converts_everything_and_keeps_layout(self):
        _b, info, st = self.run_batch({"format": "webp", "quality": 80, "size": {"mode": "keep"}})
        out = info["out_folder"]
        self.assertEqual(os.path.basename(out), "Holiday-converted")
        self.assertEqual(os.path.dirname(out), self.tmp.name)
        self.assertEqual(st["state"], "done")
        self.assertEqual((st["total"], st["ok"], st["failed"]), (5, 4, 1))
        self.assertEqual(read_size(os.path.join(out, "a.webp")), (400, 200))
        self.assertEqual(read_size(os.path.join(out, "b.webp")), (100, 300))
        self.assertEqual(read_size(os.path.join(out, "sub", "c.webp")), (50, 50))
        self.assertEqual(read_size(os.path.join(out, "sub", "deep", "d.webp")), (640, 480))

    def test_the_broken_picture_is_listed_and_does_not_stop_the_rest(self):
        _b, _info, st = self.run_batch({"format": "png"})
        self.assertEqual(st["failed"], 1)
        self.assertEqual(st["problems"][0]["name"], "broken.png")
        self.assertTrue(st["problems"][0]["error"])
        self.assertEqual(st["ok"], 4)

    def test_same_size_fits_inside_the_box_and_keeps_the_ratio(self):
        _b, info, st = self.run_batch({"format": "png", "size": {"mode": "fit", "w": 100, "h": 100,
                                                                 "no_enlarge": False}})
        out = info["out_folder"]
        self.assertEqual(read_size(os.path.join(out, "a.png")), (100, 50))      # 400x200
        self.assertEqual(read_size(os.path.join(out, "b.png")), (33, 100))      # 100x300
        self.assertEqual(read_size(os.path.join(out, "sub", "c.png")), (100, 100))   # 50x50 enlarged
        w, h = read_size(os.path.join(out, "sub", "deep", "d.png"))             # 640x480
        self.assertEqual((w, h), (100, 75))
        self.assertEqual(st["ok"], 4)

    def test_small_pictures_stay_small_when_not_enlarging(self):
        _b, info, _st = self.run_batch({"format": "png", "size": {"mode": "fit", "w": 100, "h": 100,
                                                                  "no_enlarge": True}})
        self.assertEqual(read_size(os.path.join(info["out_folder"], "sub", "c.png")), (50, 50))

    def test_originals_are_untouched(self):
        before = {rel: os.path.getsize(full) for full, rel in imagebatch.scan(self.root)["pictures"]}
        self.run_batch({"format": "jpg", "size": {"mode": "fit", "w": 20}})
        after = {rel: os.path.getsize(full) for full, rel in imagebatch.scan(self.root)["pictures"]}
        self.assertEqual(before, after)
        self.assertTrue(os.path.isfile(os.path.join(self.root, "notes.txt")))

    def test_same_names_get_a_number_instead_of_overwriting(self):
        make(os.path.join(self.root, "a.jpg"), (60, 60), "JPEG")        # a.png and a.jpg both -> a.webp
        _b, info, st = self.run_batch({"format": "webp"})
        out = info["out_folder"]
        self.assertTrue(os.path.isfile(os.path.join(out, "a.webp")))
        self.assertTrue(os.path.isfile(os.path.join(out, "a (2).webp")))
        self.assertEqual(st["ok"], 5)

    def test_a_second_run_makes_a_new_folder(self):
        _b, first, _s = self.run_batch({"format": "png"})
        _b, second, _s = self.run_batch({"format": "png"})
        self.assertNotEqual(first["out_folder"], second["out_folder"])
        self.assertEqual(os.path.basename(second["out_folder"]), "Holiday-converted (2)")
        self.assertTrue(os.path.isdir(first["out_folder"]))

    def test_jpg_from_a_see_through_picture_goes_on_white(self):
        make(os.path.join(self.root, "glass.png"), (30, 30), "PNG", mode="RGBA")
        _b, info, _st = self.run_batch({"format": "jpg"})
        with Image.open(os.path.join(info["out_folder"], "glass.jpg")) as im:
            self.assertEqual(im.mode, "RGB")
            r, g, b = im.getpixel((5, 5))
            self.assertGreater(r, 100)       # blended with white, not black

    def test_cancel_stops_and_keeps_what_was_made(self):
        for n in range(40):
            make(os.path.join(self.root, "many", "p%02d.png" % n), (1500, 1500), "PNG")
        b = imagebatch.Batch()
        info = b.start(self.root, {"format": "png"})
        b.cancel()
        b.wait()
        st = b.status()
        self.assertEqual(st["state"], "cancelled")
        self.assertLess(st["done"], st["total"])
        self.assertTrue(os.path.isdir(info["out_folder"]))

    def test_no_pictures_is_a_plain_error(self):
        empty = os.path.join(self.tmp.name, "Empty")
        os.makedirs(empty)
        with self.assertRaises(ValueError) as cm:
            imagebatch.Batch().start(empty, {})
        self.assertIn("no pictures", str(cm.exception))

    def test_missing_folder_is_a_plain_error(self):
        with self.assertRaises(ValueError):
            imagebatch.Batch().start(os.path.join(self.tmp.name, "nope"), {})

    def test_cannot_start_twice_at_once(self):
        for n in range(30):
            make(os.path.join(self.root, "many", "p%02d.png" % n), (1500, 1500), "PNG")
        b = imagebatch.Batch()
        b.start(self.root, {"format": "png"})
        with self.assertRaises(ValueError):
            b.start(self.root, {"format": "png"})
        b.cancel()
        b.wait()

    def test_fallback_folder_is_used_when_the_first_cannot_be_made(self):
        fallback = os.path.join(self.tmp.name, "Fallback")
        _b, info, st = self.run_batch({"format": "png"},
                                      parent=os.path.join(self.tmp.name, "missing", "parent"),
                                      fallback_parent=fallback)
        self.assertEqual(os.path.dirname(info["out_folder"]), fallback)
        self.assertEqual(st["state"], "done")

    def test_sizes_before_and_after_are_counted(self):
        _b, _info, st = self.run_batch({"format": "webp", "quality": 50})
        self.assertGreater(st["bytes_in"], 0)
        self.assertGreater(st["bytes_out"], 0)


if __name__ == "__main__":
    unittest.main()
