"""Tests for the PDF tool. Run with:  python -m unittest discover tests"""
import base64
import io
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pypdfium2
from PIL import Image, ImageDraw
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

import bigmove
import pdftool


def photo(w=1600, h=1200):
    return Image.merge("RGB", [Image.effect_noise((w // 8, h // 8), 60).resize((w, h)) for _ in range(3)])


def make(path, pages=3, picture=None, rotate=0, size=(400, 600), offset=0):
    """A PDF whose page n carries the words SECRETn (stored plainly) and maybe a picture."""
    w = PdfWriter()
    font = w._add_object(DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                                           NameObject("/Subtype"): NameObject("/Type1"),
                                           NameObject("/BaseFont"): NameObject("/Helvetica")}))
    if picture:
        buf = io.BytesIO()
        picture.save(buf, "PDF", quality=97)
        w.append(io.BytesIO(buf.getvalue()))
    for n in range(1, pages + 1):
        p = w.add_blank_page(*size)
        s = DecodedStreamObject()
        s.set_data(b"2 0 0 2 0 0 cm BT /F1 20 Tf 20 20 Td (SECRET%d) Tj ET" % n)     # leaves the scale changed
        p[NameObject("/Contents")] = w._add_object(s)
        p[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
        if offset:
            for b in (p.mediabox, p.cropbox):
                b.lower_left, b.upper_right = (offset, offset), (offset + size[0], offset + size[1])
        if rotate:
            p.rotate(rotate)
    with open(path, "wb") as f:
        w.write(f)
    return path


def look(data, index=0, scale=1):
    doc = pypdfium2.PdfDocument(data)
    try:
        return doc[index].render(scale=scale).to_pil().convert("RGB")
    finally:
        doc.close()


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name

    def open(self, **kw):
        pdf = pdftool.Pdf(make(os.path.join(self.dir, "doc.pdf"), **kw))
        self.addCleanup(pdf.close)
        return pdf


class PdfTest(Base):
    def test_removed_pages_are_really_gone(self):
        out = self.open(pages=3).build([0, 2])
        self.assertEqual([p.extract_text().strip() for p in PdfReader(io.BytesIO(out)).pages], ["SECRET1", "SECRET3"])
        self.assertNotIn(b"SECRET2", out)

    def test_no_pages_or_wrong_pages_are_refused(self):
        pdf = self.open()
        for pages in ([], [9], [-1]):
            with self.assertRaises(ValueError):
                pdf.build(pages)

    def test_compress_makes_pictures_smaller_and_looks_the_same(self):
        pdf = self.open(pages=1, picture=photo())
        sizes = [len(pdf.build(level=lv)) for lv in (None, "light", "medium", "strong")]
        self.assertEqual(sizes, sorted(sizes, reverse=True))
        self.assertLess(sizes[3], sizes[0] / 3)
        a, b = look(pdf.data, scale=.2), look(pdf.build(level="medium"), scale=.2)
        self.assertEqual(a.size, b.size)
        diff = [abs(x - y) for x, y in zip(a.tobytes(), b.tobytes())]
        self.assertLess(sum(diff) / len(diff), 6)
        self.assertIn("SECRET1", PdfReader(io.BytesIO(pdf.build(level="strong"))).pages[1].extract_text())

    def test_stamp_lands_where_it_was_put_on_turned_and_shifted_pages(self):
        logo = Image.new("RGB", (200, 100), (255, 0, 0))
        ImageDraw.Draw(logo).rectangle((0, 0, 99, 99), fill=(0, 0, 255))       # left half blue
        for rotate in (0, 90, 180, 270):
            for offset in (0, 50):
                with self.subTest(rotate=rotate, offset=offset):
                    pdf = self.open(pages=1, rotate=rotate, offset=offset)
                    img = look(pdf.build(stamps=[{"image": logo, "page": 0, "x": .5, "y": .1, "w": .4}]))
                    W, H = img.size
                    self.assertEqual((W, H), (600, 400) if rotate % 180 else (400, 600))
                    x, y, w = .5 * W, .1 * H, .4 * W
                    h = w / 2
                    self.assertEqual(img.getpixel((int(x + w * .25), int(y + h / 2))), (0, 0, 255))
                    self.assertEqual(img.getpixel((int(x + w * .75), int(y + h / 2))), (255, 0, 0))
                    self.assertEqual(img.getpixel((int(x - 4), int(y + h / 2))), (255, 255, 255))
                    self.assertEqual(img.getpixel((int(x + w / 2), int(y + h + 4))), (255, 255, 255))

    def test_stamp_on_one_page_or_all_and_see_through(self):
        ink = Image.new("RGBA", (100, 100), (0, 0, 0, 0))
        ImageDraw.Draw(ink).rectangle((0, 0, 49, 99), fill=(0, 0, 0, 255))
        pdf = self.open(pages=3)
        at = {"image": ink, "x": .5, "y": .5, "w": .2}

        def marks(data):
            return [look(data, i).getpixel((210, 310)) == (0, 0, 0) for i in range(3)]
        self.assertEqual(marks(pdf.build(stamps=[dict(at, page=1)])), [False, True, False])
        every = pdf.build(stamps=[dict(at, page=None)])
        self.assertEqual(marks(every), [True] * 3)
        self.assertEqual(look(every).getpixel((270, 310)), (255, 255, 255))

    def test_split_makes_one_file_per_page_in_a_new_folder(self):
        data = self.open(pages=3).build()
        first, n = pdftool.split(data, self.dir, "doc")
        second, _ = pdftool.split(data, self.dir, "doc")
        self.assertEqual((n, os.path.basename(second)), (3, "doc-pages (2)"))
        self.assertEqual(sorted(os.listdir(first)), ["doc 01.pdf", "doc 02.pdf", "doc 03.pdf"])
        with open(os.path.join(first, "doc 02.pdf"), "rb") as f:
            one = f.read()
        self.assertEqual(PdfReader(io.BytesIO(one)).pages[0].extract_text().strip(), "SECRET2")
        self.assertNotIn(b"SECRET1", one)

    def test_protected_and_broken_files_are_explained(self):
        w = PdfWriter()
        w.add_blank_page(100, 100)
        w.encrypt("pw", algorithm="RC4-128")
        path = os.path.join(self.dir, "locked.pdf")
        with open(path, "wb") as f:
            w.write(f)
        self.assertIn("password", bigmove.Api().pdf_open(path)["error"])
        bad = os.path.join(self.dir, "bad.pdf")
        with open(bad, "wb") as f:
            f.write(b"not a pdf")
        self.assertIn("error", bigmove.Api().pdf_open(bad))


class PdfApiTest(Base):
    def setUp(self):
        super().setUp()
        self.api = bigmove.Api()
        self.path = make(os.path.join(self.dir, "doc.pdf"), pages=3)
        with open(self.path, "rb") as f:
            self.before = f.read()
        info = self.api.pdf_open(self.path)
        self.assertEqual(len(info["pages"]), 3)
        self.addCleanup(lambda: self.api._pdf.close())

    def test_saves_next_to_the_original_and_never_over_it(self):
        a = self.api.pdf_save({"pages": [0, 1], "level": None, "stamps": []})
        b = self.api.pdf_save({"pages": [0, 1], "level": None, "stamps": []})
        self.assertEqual([a["name"], b["name"]], ["doc-edited.pdf", "doc-edited (2).pdf"])
        with open(self.path, "rb") as f:
            self.assertEqual(f.read(), self.before)

    def test_drawn_signature_is_placed_and_extract_and_split_work(self):
        pad = Image.new("RGBA", (300, 100), (0, 0, 0, 0))
        ImageDraw.Draw(pad).rectangle((100, 40, 199, 59), fill=(0, 0, 0, 255))
        buf = io.BytesIO()
        pad.save(buf, "PNG")
        s = self.api.pdf_sign("data:image/png;base64," + base64.b64encode(buf.getvalue()).decode())
        self.assertAlmostEqual(s["ratio"], 5)                      # the empty edge is cut off
        stamp = {"id": s["id"], "page": 1, "x": .1, "y": .5, "w": .5}
        r = self.api.pdf_save({"pages": [1], "what": "extract", "stamps": [stamp]})
        self.assertEqual(r["name"], "doc-extract.pdf")
        with open(r["path"], "rb") as f:
            self.assertEqual(look(f.read()).getpixel((100, 310)), (0, 0, 0))
        r = self.api.pdf_save({"pages": [0, 1, 2], "what": "split", "stamps": [stamp]})
        self.assertEqual((r["count"], len(os.listdir(r["path"]))), (3, 3))

    def test_nothing_is_saved_when_compressing_does_not_help(self):
        with mock.patch.object(pdftool.Pdf, "build", return_value=self.before + b"  "):
            r = self.api.pdf_save({"pages": [0, 1, 2], "level": "strong", "stamps": []})
        self.assertTrue(r["same"])
        self.assertEqual(os.listdir(self.dir), ["doc.pdf"])


if __name__ == "__main__":
    unittest.main()
