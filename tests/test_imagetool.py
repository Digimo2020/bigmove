import base64
import io
import os
import sys
import tempfile
import unittest

from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import imagetool  # noqa: E402


def photo(w=200, h=100, mode="RGB", color=(10, 120, 200)):
    img = Image.new(mode, (w, h), color if mode == "RGB" else color + (255,))
    return img


class ImageToolTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def test_picture_names(self):
        self.assertTrue(imagetool.is_picture_name("A.JPG"))
        self.assertTrue(imagetool.is_picture_name("x.webp"))
        self.assertFalse(imagetool.is_picture_name("notes.txt"))

    def test_clean_modes(self):
        self.assertEqual(imagetool.clean(Image.new("L", (4, 4), 90)).mode, "RGB")
        self.assertEqual(imagetool.clean(Image.new("CMYK", (4, 4))).mode, "RGB")
        self.assertEqual(imagetool.clean(Image.new("LA", (4, 4))).mode, "RGBA")
        p = Image.new("P", (4, 4))
        self.assertEqual(imagetool.clean(p).mode, "RGB")
        p.info["transparency"] = 0
        self.assertEqual(imagetool.clean(p).mode, "RGBA")
        self.assertEqual(imagetool.clean(Image.new("I;16", (4, 4), 40000)).mode, "RGB")

    def test_has_alpha(self):
        self.assertFalse(imagetool.has_alpha(photo()))
        self.assertFalse(imagetool.has_alpha(photo(mode="RGBA")))        # fully solid
        see = Image.new("RGBA", (4, 4), (0, 0, 0, 0))
        self.assertTrue(imagetool.has_alpha(see))

    def test_load_turns_phone_photos_upright(self):
        img = Image.new("RGB", (60, 30), (255, 0, 0))
        exif = Image.Exif()
        exif[0x0112] = 6                                    # "rotate 90 degrees clockwise to view"
        path = os.path.join(self.tmp.name, "phone.jpg")
        img.save(path, "JPEG", exif=exif)
        out, fmt, size = imagetool.load(path)
        self.assertEqual(out.size, (30, 60))
        self.assertEqual(fmt, "JPEG")
        self.assertEqual(size, os.path.getsize(path))

    def test_preview_is_small_data_url(self):
        url = imagetool.preview(photo(3000, 1500))
        self.assertTrue(url.startswith("data:image/jpeg;base64,"))
        im = Image.open(io.BytesIO(base64.b64decode(url.split(",", 1)[1])))
        self.assertEqual(im.size, (1400, 700))
        see = Image.new("RGBA", (50, 50), (0, 0, 0, 0))
        self.assertTrue(imagetool.preview(see).startswith("data:image/png;base64,"))

    def test_clamp_box(self):
        self.assertEqual(imagetool.clamp_box((-5, 10.4, 500, 90.6), (200, 100)), (0, 10, 200, 91))
        self.assertEqual(imagetool.clamp_box((50, 60, 10, 20), (200, 100)), (10, 20, 50, 60))

    def test_target_size(self):
        self.assertEqual(imagetool.target_size((200, 100), None), (200, 100))
        self.assertEqual(imagetool.target_size((200, 100), {"mode": "percent", "percent": 50}), (100, 50))
        self.assertEqual(imagetool.target_size((200, 100), {"mode": "size", "w": 50, "keep": True}), (50, 25))
        self.assertEqual(imagetool.target_size((200, 100), {"mode": "size", "h": 20, "keep": True}), (40, 20))
        self.assertEqual(imagetool.target_size((200, 100), {"mode": "size", "w": 90, "h": 90, "keep": False}), (90, 90))
        self.assertEqual(imagetool.target_size((3, 3), {"mode": "percent", "percent": 1}), (1, 1))
        with self.assertRaises(ValueError):
            imagetool.target_size((200, 100), {"mode": "size", "w": 99999, "h": 10, "keep": False})
        with self.assertRaises(ValueError):
            imagetool.target_size((200, 100), {"mode": "percent", "percent": 0})

    def test_render_crop_then_resize(self):
        img = photo(200, 100)
        img.putpixel((50, 20), (255, 0, 0))
        out = imagetool.render(img, crop=(50, 20, 150, 70), resize={"mode": "percent", "percent": 50})
        self.assertEqual(out.size, (50, 25))
        same = imagetool.render(img, crop=(0, 0, 200, 100))
        self.assertIs(same, img)
        with self.assertRaises(ValueError):
            imagetool.render(img, crop=(10, 10, 10, 60))

    def test_encode_each_type(self):
        img = photo(40, 30)
        for fmt, magic in (("png", b"\x89PNG"), ("jpg", b"\xff\xd8"), ("webp", b"RIFF")):
            data = imagetool.encode(img, fmt, 80)
            self.assertTrue(data.startswith(magic), fmt)
            back = Image.open(io.BytesIO(data))
            self.assertEqual(back.size, (40, 30))
        with self.assertRaises(ValueError):
            imagetool.encode(img, "bmp")

    def test_jpg_puts_see_through_on_white(self):
        see = Image.new("RGBA", (10, 10), (255, 0, 0, 0))
        back = Image.open(io.BytesIO(imagetool.encode(see, "jpg", 95))).convert("RGB")
        r, g, b = back.getpixel((5, 5))
        self.assertTrue(r > 240 and g > 240 and b > 240)
        png = Image.open(io.BytesIO(imagetool.encode(see, "png")))
        self.assertEqual(png.convert("RGBA").getpixel((5, 5))[3], 0)       # PNG keeps it see-through

    def test_lower_quality_makes_smaller_jpg(self):
        import random
        random.seed(1)
        noisy = Image.effect_noise((120, 120), 60).convert("RGB")
        self.assertLess(len(imagetool.encode(noisy, "jpg", 30)), len(imagetool.encode(noisy, "jpg", 95)))
        self.assertEqual(imagetool.estimate(noisy, "jpg", 30), len(imagetool.encode(noisy, "jpg", 30)))

    def test_save_new_never_overwrites(self):
        a = imagetool.save_new(b"one", self.tmp.name, "holiday", "jpg")
        b = imagetool.save_new(b"two", self.tmp.name, "holiday", "jpg")
        c = imagetool.save_new(b"three", self.tmp.name, "holiday", "png")
        self.assertEqual([os.path.basename(p) for p in (a, b, c)],
                         ["holiday-edited.jpg", "holiday-edited (2).jpg", "holiday-edited.png"])
        with open(a, "rb") as f:
            self.assertEqual(f.read(), b"one")

    def test_human_size(self):
        self.assertEqual(imagetool.human_size(None), "")
        self.assertEqual(imagetool.human_size(512), "512 B")
        self.assertEqual(imagetool.human_size(2048), "2 KB")
        self.assertEqual(imagetool.human_size(1536), "1.5 KB")
        self.assertEqual(imagetool.human_size(5 * 1024 * 1024), "5 MB")


if __name__ == "__main__":
    unittest.main()
