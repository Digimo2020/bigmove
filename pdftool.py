"""The PDF tool: look at the pages, drop or separate some, place a signature or logo, and make
the file smaller. No window code. The opened file is never changed: every save is a NEW file.

pdfium draws the pages; pypdf writes the new file.
"""
import base64
import io
import os
import re
import threading

import pypdfium2
from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (ArrayObject, DecodedStreamObject, DictionaryObject,
                           NameObject, NumberObject, StreamObject)

import imagetool

# level -> (dots per inch a full-page picture keeps, JPG quality)
LEVELS = {"light": (200, 82), "medium": (150, 68), "strong": (100, 50)}
STAMP_SIDE = 1200                 # a placed signature or logo is stored at most this big
SMALL_IMAGE = 4096                # pictures of fewer bytes are not worth touching

_pdfium = threading.Lock()        # pdfium may only be used by one thread at a time


def _name(value):
    return str(value) if value is not None else ""


def _put(writer, stream):
    """Add a stream to the new file and return the reference to it."""
    return writer._add_object(stream)


def _stream(data, entries, encoded=False):
    s = StreamObject() if encoded else DecodedStreamObject()
    s.set_data(data) if not encoded else setattr(s, "_data", data)
    for key, value in entries.items():
        s[NameObject(key)] = value
    return s


# ---------- making it smaller ----------
def _channels(space):
    """How many colour channels a plain colour space has; None for the ones left alone
    (print colours and other special ones could change their look)."""
    space = space.get_object() if space is not None else None
    if isinstance(space, ArrayObject) and space:
        kind = _name(space[0])
        if kind == "/ICCBased":
            n = space[1].get_object().get("/N")
            return int(n) if n in (1, 3) else None
        if kind == "/Indexed":
            return 3 if _channels(space[1]) else None
        return None
    return {"/DeviceRGB": 3, "/DeviceGray": 1}.get(_name(space))


def _smaller_image(obj, longest, quality):
    """The picture again as a smaller JPG stream, or None when it should stay as it is."""
    if obj.get("/ImageMask") or "/Mask" in obj or "/Decode" in obj or obj.get("/BitsPerComponent") == 1:
        return None
    old = len(obj._data)
    if old < SMALL_IMAGE or not _channels(obj.get("/ColorSpace")):
        return None
    img = obj.decode_as_image()
    if img is None or img.mode in ("CMYK", "1"):
        return None
    img = img.convert("L" if img.mode in ("L", "LA") else "RGB")      # see-through parts live in /SMask
    if max(img.size) > longest:
        img.thumbnail((longest, longest), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=quality, optimize=True)
    if buf.tell() >= old * 0.95:
        return None
    space, channels = obj["/ColorSpace"], 1 if img.mode == "L" else 3
    keeps = isinstance(space.get_object(), ArrayObject) and _name(space.get_object()[0]) == "/ICCBased" \
        and _channels(space) == channels
    new = _stream(buf.getvalue(), {
        "/Type": NameObject("/XObject"), "/Subtype": NameObject("/Image"),
        "/Width": NumberObject(img.width), "/Height": NumberObject(img.height),
        "/BitsPerComponent": NumberObject(8), "/Filter": NameObject("/DCTDecode"),
        "/ColorSpace": obj.raw_get("/ColorSpace") if keeps else
        NameObject("/DeviceGray" if channels == 1 else "/DeviceRGB")}, encoded=True)
    for key in ("/SMask", "/Intent", "/Interpolate", "/OC"):
        if key in obj:
            new[NameObject(key)] = obj.raw_get(key)
    return new


def _shrink(writer, level):
    dpi, quality = LEVELS[level]
    done, visited = {}, set()

    def walk(resources, longest):
        resources = resources.get_object() if resources is not None else None
        if not isinstance(resources, DictionaryObject) or id(resources) in visited:
            return
        visited.add(id(resources))
        xobjects = resources.get("/XObject")
        xobjects = xobjects.get_object() if xobjects is not None else {}
        for key in list(xobjects):
            ref = xobjects.raw_get(key)
            obj = ref.get_object()
            if not isinstance(obj, StreamObject):
                continue
            if obj.get("/Subtype") == "/Form":
                walk(obj.get("/Resources"), longest)
            elif obj.get("/Subtype") == "/Image":
                if id(obj) not in done:
                    try:
                        new = _smaller_image(obj, longest, quality)
                    except Exception:
                        new = None               # a picture we cannot read stays exactly as it was
                    done[id(obj)] = _put(writer, new) if new is not None else None
                if done[id(obj)] is not None:
                    xobjects[NameObject(key)] = done[id(obj)]

    for page in writer.pages:
        box = page.cropbox
        walk(page.get("/Resources"), max(200, int(max(box.width, box.height) / 72 * dpi)))
        try:
            page.compress_content_streams(level=9)
        except Exception:
            pass


# ---------- signature and logo ----------
def _stamp_image(writer, img):
    img = imagetool.clean(img)
    if max(img.size) > STAMP_SIDE:
        img = img.copy()
        img.thumbnail((STAMP_SIDE, STAMP_SIDE), Image.LANCZOS)

    def add(plane, space, extra):
        return _put(writer, _stream(plane.tobytes(), {
            "/Type": NameObject("/XObject"), "/Subtype": NameObject("/Image"),
            "/Width": NumberObject(img.width), "/Height": NumberObject(img.height),
            "/BitsPerComponent": NumberObject(8), "/ColorSpace": NameObject(space), **extra}).flate_encode())

    extra = {"/SMask": add(img.getchannel("A"), "/DeviceGray", {})} if imagetool.has_alpha(img) else {}
    return add(img.convert("RGB"), "/DeviceRGB", extra)


def stamp_matrix(box, rotation, x, y, w, ratio):
    """Where a picture goes on the page. x, y (from the top left) and w are parts of the page as
    it is seen; ratio is width / height of the picture. Returns the six PDF matrix numbers."""
    left, bottom, right, top = box
    pw, ph = right - left, top - bottom
    turned = rotation % 180 == 90
    sw, sh = (ph, pw) if turned else (pw, ph)                 # the page as it is seen
    iw = max(0.01, min(1.0, w)) * sw
    ih = iw / ratio
    if ih > sh:
        iw, ih = sh * ratio, sh
    dx = max(0.0, min(x * sw, sw - iw))
    dy = max(0.0, min(sh - y * sh - ih, sh - ih))             # from the bottom

    def user(px, py):
        px, py = {0: (px, py), 90: (pw - py, px), 180: (pw - px, ph - py), 270: (py, ph - px)}[rotation % 360]
        return left + px, bottom + py

    o, u, v = user(dx, dy), user(dx + iw, dy), user(dx, dy + ih)
    return u[0] - o[0], u[1] - o[1], v[0] - o[0], v[1] - o[1], o[0], o[1]


def _place(writer, page, name, ref, matrix):
    """Draw the picture on top of the page. The old drawing is wrapped so it cannot move it."""
    resources = page.get("/Resources")
    resources = DictionaryObject(resources.get_object()) if resources is not None else DictionaryObject()
    xobjects = resources.get("/XObject")
    xobjects = DictionaryObject(xobjects.get_object()) if xobjects is not None else DictionaryObject()
    xobjects[NameObject(name)] = ref
    resources[NameObject("/XObject")] = xobjects             # own copies: pages often share these
    page[NameObject("/Resources")] = resources

    old = page.raw_get("/Contents") if "/Contents" in page else None
    if old is None:
        parts = []
    elif isinstance(old.get_object(), ArrayObject):
        parts = list(old.get_object())
    else:
        parts = [old]
    draw = "\nQ\nq %s cm %s Do Q\n" % (" ".join("%.4f" % n for n in matrix), name)
    page[NameObject("/Contents")] = ArrayObject(
        [_put(writer, _stream(b"q\n", {}))] + parts + [_put(writer, _stream(draw.encode("ascii"), {}))])


# ---------- the open file ----------
class Pdf:
    def __init__(self, path):
        with open(path, "rb") as f:
            self.data = f.read()
        self.path = path
        self.stem = os.path.splitext(os.path.basename(path))[0]
        self.reader = PdfReader(io.BytesIO(self.data), strict=False)
        if self.reader.is_encrypted:
            raise ValueError("This PDF is protected with a password. Save a copy without the password first.")
        with _pdfium:
            self.doc = pypdfium2.PdfDocument(self.data)
            try:
                self.sizes = [tuple(self.doc.get_page_size(i)) for i in range(len(self.doc))]
            except Exception:
                self.doc.close()
                raise
        if not self.sizes or len(self.sizes) != len(self.reader.pages):
            self.close()
            raise ValueError("This PDF is damaged and cannot be edited.")

    @property
    def signed(self):
        """True when it carries a certified digital signature, which any new copy loses."""
        form = self.reader.trailer["/Root"].get("/AcroForm")
        return bool(form is not None and int(form.get_object().get("/SigFlags", 0) or 0) & 1)

    def close(self):
        with _pdfium:
            if self.doc is not None:
                self.doc.close()
                self.doc = None

    def draw(self, index, width):
        """One page as a data URL, about `width` pixels wide."""
        with _pdfium:
            if self.doc is None:
                raise ValueError("The PDF is closed.")
            page = self.doc[index]
            try:
                w, h = self.sizes[index]
                scale = min(width / max(w, 1), 3000 / max(w, h, 1))
                img = page.render(scale=scale).to_pil().convert("RGB")
            finally:
                page.close()
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=85)
        return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")

    def build(self, pages=None, stamps=(), level=None):
        """The new file as bytes. pages: page numbers from 0, in order (None = all).
        stamps: [{"image": Pillow picture, "page": 0 or None for every page, "x", "y", "w"}]."""
        count = len(self.sizes)
        pages = list(range(count)) if pages is None else [int(p) for p in pages]
        if not pages:
            raise ValueError("No pages are left. Keep at least one.")
        if any(p < 0 or p >= count for p in pages):
            raise ValueError("That page does not exist.")
        if pages == list(range(count)):
            writer = PdfWriter(clone_from=PdfReader(io.BytesIO(self.data), strict=False))
        else:
            writer = PdfWriter()                              # a fresh file: removed pages are truly gone
            writer.append(self.reader, pages=pages, import_outline=False)
        if level in LEVELS:
            _shrink(writer, level)
        for n, stamp in enumerate(stamps):
            img = stamp["image"]
            ref = _stamp_image(writer, img)
            for at, original in enumerate(pages):
                if stamp.get("page") is None or stamp["page"] == original:
                    page = writer.pages[at]
                    b = page.cropbox
                    box = tuple(float(v) for v in (b.left, b.bottom, b.right, b.top))
                    _place(writer, page, "/DigimoStamp%d" % n, ref,
                           stamp_matrix(box, page.rotation, float(stamp["x"]), float(stamp["y"]),
                                        float(stamp["w"]), img.width / img.height))
        if level in LEVELS or len(pages) != count:
            writer.compress_identical_objects(remove_duplicates=True, remove_unreferenced=True)
        out = io.BytesIO()
        writer.write(out)
        return out.getvalue()


def split(data, folder, stem):
    """Every page as its own PDF in a NEW folder. Returns (folder, number of files)."""
    reader = PdfReader(io.BytesIO(data), strict=False)
    base, n = os.path.join(folder, stem + "-pages"), 1
    while True:
        target = base if n == 1 else "%s (%d)" % (base, n)
        try:
            os.makedirs(target)
            break
        except FileExistsError:
            n += 1
    digits = max(2, len(str(len(reader.pages))))
    for i in range(len(reader.pages)):
        writer = PdfWriter()
        writer.append(reader, pages=[i], import_outline=False)
        writer.compress_identical_objects(remove_duplicates=False, remove_unreferenced=True)
        with open(os.path.join(target, "%s %0*d.pdf" % (stem, digits, i + 1)), "xb") as f:
            writer.write(f)
    return target, len(reader.pages)


def picture_from_url(url):
    """The drawn signature arrives from the window as a PNG data URL. The empty edge is cut off."""
    m = re.match(r"data:image/png;base64,(.+)$", str(url), re.S)
    if not m:
        raise ValueError("The signature could not be read.")
    img = Image.open(io.BytesIO(base64.b64decode(m.group(1)))).convert("RGBA")
    box = img.getchannel("A").getbbox()
    if not box:
        raise ValueError("Draw your signature first.")
    return img.crop(box)
