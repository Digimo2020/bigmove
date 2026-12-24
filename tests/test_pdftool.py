"""Tests for the PDF tool. Run with:  python -m unittest discover tests"""
import base64
import io
import os
import shutil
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
                    img = look(pdf.build(items=[{"image": logo, "page": 0, "x": .5, "y": .1, "w": .4}]))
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
        self.assertEqual(marks(pdf.build(items=[dict(at, page=1)])), [False, True, False])
        every = pdf.build(items=[dict(at, page=None)])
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


class WriteTest(Base):
    def test_text_lands_upright_on_turned_and_shifted_pages(self):
        for rotate in (0, 90, 180, 270):
            for offset in (0, 50):
                with self.subTest(rotate=rotate, offset=offset):
                    pdf = self.open(pages=1, rotate=rotate, offset=offset)
                    out = pdf.build(items=[{"kind": "text", "page": 0, "x": .25, "y": .5, "size": 40, "color": "#ff0000",
                                            "text": "\u00c7\u00e3o \u20ac\nLL"}])
                    self.assertIn("\u00c7\u00e3o \u20ac", PdfReader(io.BytesIO(out)).pages[0].extract_text())
                    img = look(out)
                    red = [(x, y) for y in range(img.height) for x in range(img.width)
                           if img.getpixel((x, y))[0] > 200 and img.getpixel((x, y))[1] < 60]
                    xs, ys = [p[0] for p in red], [p[1] for p in red]
                    self.assertAlmostEqual(min(xs), .25 * img.width, delta=6)
                    self.assertAlmostEqual(max(ys), .5 * img.height + 48, delta=2)      # second line, 1.2 sizes lower
                    self.assertGreater(max(xs) - min(xs), 80)                           # reads from left to right

    def test_letters_the_font_lacks_are_refused(self):
        with self.assertRaises(ValueError):
            self.open(pages=1).build(items=[{"kind": "text", "x": 0, "y": .5, "size": 9, "color": "#000000", "text": "\u09ac"}])

    def test_highlight_colors_the_paper_and_keeps_the_letters(self):
        pdf = self.open(pages=1)
        before = look(pdf.data)
        out = look(pdf.build(items=[{"kind": "mark", "page": 0, "x": 0, "y": .85, "w": 1, "h": .15, "color": "#ffe14d"}]))
        dark = [(x, y) for y in range(515, 599) for x in range(400) if before.getpixel((x, y)) == (0, 0, 0)]
        self.assertGreater(len(dark), 50)
        self.assertTrue(all(out.getpixel(p) == (0, 0, 0) for p in dark))
        self.assertEqual(out.getpixel((390, 520)), (255, 225, 77))
        self.assertEqual(out.getpixel((390, 400)), (255, 255, 255))

    def test_editing_takes_the_old_words_out_and_can_be_undone(self):
        pdf = self.open(pages=2)
        box, turn = pdf._shape(0)
        x, y = pdftool.to_seen(box, turn, 60, 46)
        line = pdf.line(0, x, y)
        self.assertEqual((line["text"], line["size"], line["color"], line["font"]), ("SECRET1", 40, "#000000", "sans"))
        self.assertAlmostEqual(line["x"], 40 / 400, delta=.01)
        self.assertAlmostEqual(line["y"], 1 - 40 / 600, delta=.005)
        pdf.take_out([[0] + line["at"]])
        self.assertIsNone(pdf.line(0, x, y))
        out = pdf.build(items=[{"kind": "text", "page": 0, "x": line["x"], "y": line["y"], "size": 40,
                                "color": "#000000", "text": "PUBLIC"}])
        texts = [p.extract_text().strip() for p in PdfReader(io.BytesIO(out)).pages]
        self.assertEqual(texts, ["PUBLIC", "SECRET2"])
        self.assertNotIn(b"SECRET1", out)
        pdf.take_out([])
        self.assertEqual(pdf.build([0, 1]), pdf.build())
        self.assertIn("SECRET1", PdfReader(io.BytesIO(pdf.build())).pages[0].extract_text())

    def test_turned_text_is_refused_and_empty_paper_is_nothing(self):
        pdf = self.open(pages=1, rotate=90)
        self.assertIsNone(pdf.line(0, .9, .9))
        with self.assertRaises(ValueError):
            pdf.line(0, *pdftool.to_seen(*pdf._shape(0), 60, 46))


def make_form(path):
    from pypdf.generic import ArrayObject, BooleanObject, FloatObject, NumberObject, TextStringObject
    w = PdfWriter()
    N, T = NameObject, TextStringObject

    def d(**kw):
        return DictionaryObject({N("/" + k): v for k, v in kw.items()})
    font = w._add_object(d(Type=N("/Font"), Subtype=N("/Type1"), BaseFont=N("/Helvetica"), Encoding=N("/WinAnsiEncoding")))
    refs = []
    for _ in range(2):
        page = w.add_blank_page(400, 600)
        page[N("/Annots")] = ArrayObject()

    def add(page, rect, **kw):
        ref = w._add_object(d(Type=N("/Annot"), Subtype=N("/Widget"), Rect=ArrayObject(FloatObject(v) for v in rect),
                              F=NumberObject(4), DA=T("/Helv 12 Tf 0 g"), **kw))
        w.pages[page]["/Annots"].append(ref)
        refs.append(ref)

    def look_of(ink):
        s = DecodedStreamObject()
        s.set_data(b"0 0 20 20 re f" if ink else b"")
        s.update(d(Type=N("/XObject"), Subtype=N("/Form"), BBox=ArrayObject(NumberObject(v) for v in (0, 0, 20, 20))))
        return w._add_object(s)
    add(0, (100, 500, 300, 520), FT=N("/Tx"), T=T("full_name"), TU=T("Your name"))
    add(0, (100, 460, 120, 480), FT=N("/Btn"), T=T("agree"), V=N("/Off"), AS=N("/Off"), AP=d(N=d(Yes=look_of(True), Off=look_of(False))))
    add(0, (100, 420, 300, 440), FT=N("/Ch"), Ff=NumberObject(1 << 17), T=T("country"), Opt=ArrayObject([T("Portugal"), T("Spain")]))
    add(1, (100, 500, 300, 520), FT=N("/Tx"), T=T("email"), V=T("old@example.com"))
    add(1, (100, 400, 300, 420), FT=N("/Tx"), T=T("fixed"), Ff=NumberObject(1))
    w._root_object[N("/AcroForm")] = d(Fields=ArrayObject(refs), DA=T("/Helv 12 Tf 0 g"), DR=d(Font=d(Helv=font)))
    with open(path, "wb") as f:
        w.write(f)
    return path


class FormTest(Base):
    def setUp(self):
        super().setUp()
        self.pdf = pdftool.Pdf(make_form(os.path.join(self.dir, "form.pdf")))
        self.addCleanup(self.pdf.close)

    def test_boxes_are_found(self):
        a, b = self.pdf.fields(0), self.pdf.fields(1)
        self.assertEqual([(f["name"], f["kind"]) for f in a], [("full_name", "text"), ("agree", "check"), ("country", "choice")])
        self.assertEqual((a[0]["tip"], a[1]["on"], a[2]["options"][1]), ("Your name", "/Yes", ["Spain", "Spain"]))
        for got, want in zip(a[0]["box"], (.25, 80 / 600, .5, 20 / 600)):
            self.assertAlmostEqual(got, want)
        self.assertEqual([(f["name"], f["value"]) for f in b], [("email", "old@example.com")])      # the fixed one is left out

    def test_filled_boxes_are_saved_and_seen(self):
        out = self.pdf.build(values={"full_name": "Jo\u00e3o", "agree": "/Yes", "country": "Spain", "email": ""})
        got = PdfReader(io.BytesIO(out)).get_fields()
        self.assertEqual([got[k].get("/V") for k in ("full_name", "agree", "country", "email")], ["Jo\u00e3o", "/Yes", "Spain", ""])
        doc = pypdfium2.PdfDocument(out)
        doc.init_forms()
        img = doc[0].render().to_pil().convert("L")
        doc.close()
        self.assertLess(min(img.crop((100, 80, 300, 100)).tobytes()), 120)
        self.assertEqual(img.getpixel((110, 130)), 0)
        self.assertLess(min(img.crop((100, 160, 300, 180)).tobytes()), 120)

    def test_filled_form_survives_removing_a_page(self):
        out = self.pdf.build([0], values={"full_name": "Ana"})
        self.assertEqual(PdfReader(io.BytesIO(out)).get_fields()["full_name"].get("/V"), "Ana")


class PenTest(Base):
    def test_a_drawing_lands_where_it_was_drawn_on_turned_pages_too(self):
        pen = {"kind": "pen", "page": 0, "x": .2, "y": .3, "w": .5, "h": .2, "color": "#c81e1e", "size": 6}
        for turn in (0, 90, 180, 270):
            path = make(os.path.join(self.dir, "p%d.pdf" % turn))
            writer = pdftool.PdfWriter(clone_from=path)
            writer.pages[0].rotate(turn)
            writer.write(path)
            pdf = pdftool.Pdf(path)
            self.addCleanup(pdf.close)
            out = look(pdf.build(items=[dict(pen, pts=[[0, 0], [.5, 0], [1, 0], [1, .5], [1, 1]])]))
            w, h = out.size
            for x, y, inked in ((.3, .3, True), (.7, .45, True), (.45, .4, False)):
                r, g, _ = out.getpixel((int(x * w), int(y * h)))
                self.assertEqual(r > 150 and g < 90, inked, (turn, x, y))

    def test_a_dot_is_drawn_and_nonsense_is_refused(self):
        pdf = pdftool.Pdf(make(os.path.join(self.dir, "d.pdf")))
        self.addCleanup(pdf.close)
        dot = {"kind": "pen", "page": 0, "x": .5, "y": .5, "w": .001, "h": .001, "color": "#000000", "size": 12, "pts": [[0, 0]]}
        out = look(pdf.build(items=[dot]))
        self.assertLess(max(out.getpixel((out.width // 2, out.height // 2))), 90)
        for bad in ({"pts": []}, {"color": "red"}):
            with self.assertRaises(ValueError):
                pdf.build(items=[dict(dot, **bad)])


class LeftToTheReaderTest(Base):
    def test_values_that_the_reader_draws_stay_visible(self):
        """Some forms hold a value without its picture and ask the reader to draw it."""
        path = os.path.join(self.dir, "lazy.pdf")
        shutil.copyfile(bigmove.resource("ui", "sample-form.pdf"), path)
        writer = pdftool.PdfWriter(clone_from=path)
        writer.update_page_form_field_values(list(writer.pages), {"city": "Faro"}, auto_regenerate=True)
        writer.write(path)
        pdf = pdftool.Pdf(path)
        self.addCleanup(pdf.close)
        for pages in (None, [0]):
            form = PdfReader(io.BytesIO(pdf.build(pages, values={"full_name": "Ana"}))).trailer["/Root"]["/AcroForm"]
            self.assertTrue(form["/NeedAppearances"])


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

    def read(self, path=None):
        with open(path or self.path, "rb") as f:
            return f.read()

    def pick(self, target):
        self.api._window = mock.Mock()
        self.api._window.create_file_dialog.return_value = target

    def test_save_changes_the_original_and_restore_brings_it_back(self):
        os.chmod(self.path, 0o640)
        opts = {"what": "save", "pages": [0, 1], "level": None, "items": []}
        r = self.api.pdf_save(opts)
        self.assertEqual((r["name"], r["original"], os.listdir(self.dir)), ("doc.pdf", True, ["doc.pdf"]))
        self.assertEqual(len(PdfReader(self.path).pages), 2)
        if os.name == "posix":
            self.assertEqual(os.stat(self.path).st_mode & 0o777, 0o640)
        r = self.api.pdf_save(dict(opts, pages=[2]))               # saving again starts from the opened pages
        self.assertEqual(PdfReader(self.path).pages[0].extract_text().strip(), "SECRET3")
        self.assertIsNone(self.api.pdf_restore())
        self.assertEqual(self.read(), self.before)

    def test_save_never_writes_over_someone_elses_change(self):
        with open(self.path, "ab") as f:
            f.write(b"% new")
        self.assertIn("Another program", self.api.pdf_save({"what": "save", "pages": [0], "items": []})["error"])
        self.assertIn("Another program", self.api.pdf_restore())
        self.assertEqual(self.read(), self.before + b"% new")
        os.remove(self.path)
        self.assertIn("moved or deleted", self.api.pdf_save({"what": "save", "pages": [0], "items": []})["error"])
        self.assertEqual(os.listdir(self.dir), [])

    def test_a_failed_save_leaves_the_original_whole(self):
        with mock.patch("bigmove.os.replace", side_effect=PermissionError):
            r = self.api.pdf_save({"what": "save", "pages": [0], "items": []})
        self.assertIn("could not be changed", r["error"])
        self.assertEqual((os.listdir(self.dir), self.read()), (["doc.pdf"], self.before))

    def test_a_signed_original_is_only_exported(self):
        with mock.patch.object(pdftool.Pdf, "signed", True):
            self.assertIn("digital signature", self.api.pdf_save({"what": "save", "pages": [0], "items": []})["error"])
            self.pick(self.path)
            self.assertIn("digital signature", self.api.pdf_save({"what": "export", "pages": [0], "items": []})["error"])
        self.assertEqual(self.read(), self.before)

    def test_export_makes_a_new_file_where_the_user_wants(self):
        opts = {"what": "export", "pages": [0, 1], "level": None, "items": []}
        self.pick(None)
        self.assertEqual(self.api.pdf_save(opts), {"cancelled": True})
        self.pick((os.path.join(self.dir, "new.pdf"),))
        self.assertEqual(self.api.pdf_save(opts)["name"], "new.pdf")
        self.assertEqual(self.api._window.create_file_dialog.call_args.kwargs["save_filename"], "doc-edited.pdf")
        self.pick(os.path.join(self.dir, "new"))                   # no ending typed: must not replace new.pdf
        self.assertEqual(self.api.pdf_save(opts)["name"], "new (2).pdf")
        self.assertEqual(self.read(), self.before)
        self.pick(os.path.join(self.dir, "same.pdf"))
        self.api.pdf_save(dict(opts, pages=[0, 1, 2]))
        self.assertEqual(self.read(os.path.join(self.dir, "same.pdf")), self.before)       # nothing changed: an exact copy

    def test_unknown_way_to_save_is_refused(self):
        self.assertIn("error", self.api.pdf_save({"pages": [0], "items": []}))

    def test_practice_form_opens_as_a_copy_with_boxes(self):
        info = self.api.pdf_sample()
        self.addCleanup(shutil.rmtree, os.path.dirname(info["path"]))
        self.assertTrue(info["sample"] and info["form"])
        names = [f["name"] for p in (0, 1) for f in self.api.pdf_fields(p)]
        self.assertGreater(len(names), 18)
        r = self.api.pdf_save({"what": "save", "pages": [0, 1], "items": [], "values": {"full_name": "Jo\u00e3o", "country": "Portugal", "terms": "/Yes"}})
        self.assertTrue(r["original"], r)
        got = PdfReader(info["path"]).get_fields()
        self.assertEqual([got[k].get("/V") for k in ("full_name", "country", "terms")], ["Jo\u00e3o", "Portugal", "/Yes"])
        self.assertNotIn(b"Jo\xe3o", self.read(bigmove.resource("ui", "sample-form.pdf")))

    def test_drawn_signature_is_placed_and_extract_and_split_work(self):
        pad = Image.new("RGBA", (300, 100), (0, 0, 0, 0))
        ImageDraw.Draw(pad).rectangle((100, 40, 199, 59), fill=(0, 0, 0, 255))
        buf = io.BytesIO()
        pad.save(buf, "PNG")
        s = self.api.pdf_sign("data:image/png;base64," + base64.b64encode(buf.getvalue()).decode())
        self.assertAlmostEqual(s["ratio"], 5)                      # the empty edge is cut off
        stamp = {"id": s["id"], "page": 1, "x": .1, "y": .5, "w": .5}
        r = self.api.pdf_save({"pages": [1], "what": "extract", "items": [stamp]})
        self.assertEqual(r["name"], "doc-extract.pdf")
        with open(r["path"], "rb") as f:
            self.assertEqual(look(f.read()).getpixel((100, 310)), (0, 0, 0))
        r = self.api.pdf_save({"pages": [0, 1, 2], "what": "split", "items": [stamp]})
        self.assertEqual((r["count"], len(os.listdir(r["path"]))), (3, 3))

    def test_nothing_is_saved_when_compressing_does_not_help(self):
        with mock.patch.object(pdftool.Pdf, "build", return_value=self.before + b"  "):
            r = self.api.pdf_save({"what": "save", "pages": [0, 1, 2], "level": "strong", "items": []})
        self.assertTrue(r["same"])
        self.assertEqual(os.listdir(self.dir), ["doc.pdf"])


if __name__ == "__main__":
    unittest.main()
