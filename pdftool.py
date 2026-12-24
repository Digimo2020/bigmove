"""The PDF tool: look at the pages, drop or separate some, write, highlight and change text, fill
in forms, place a signature or logo, and make the file smaller. No window code. The opened file is never changed: every save is a NEW file.

pdfium draws the pages; pypdf writes the new file.
"""
import base64
import ctypes
import io
import math
import os
import re
import threading

import pypdfium2
import pypdfium2.raw as raw
from PIL import Image, ImageChops, ImageDraw
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (ArrayObject, ContentStream, DecodedStreamObject, DictionaryObject,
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


def _seen(box, rotation):
    """Width and height of the page as it is seen."""
    pw, ph = box[2] - box[0], box[3] - box[1]
    return (ph, pw) if rotation % 180 == 90 else (pw, ph)


def to_page(box, rotation, dx, dy):
    """A point measured from the bottom left of the page as it is seen -> PDF coordinates."""
    pw, ph = box[2] - box[0], box[3] - box[1]
    x, y = {0: (dx, dy), 90: (pw - dy, dx), 180: (pw - dx, ph - dy), 270: (dy, ph - dx)}[rotation % 360]
    return box[0] + x, box[1] + y


def to_seen(box, rotation, x, y):
    """PDF coordinates -> parts (0 to 1) of the page as it is seen, from the top left."""
    pw, ph = box[2] - box[0], box[3] - box[1]
    x, y = x - box[0], y - box[1]
    dx, dy = {0: (x, y), 90: (y, pw - x), 180: (pw - x, ph - y), 270: (ph - y, x)}[rotation % 360]
    sw, sh = _seen(box, rotation)
    return dx / sw, 1 - dy / sh


def _matrix(box, rotation, dx, dy, w, h):
    """The six PDF numbers that put a 1 x 1 drawing, w by h big, upright on the page as it is seen."""
    o, u, v = (to_page(box, rotation, *p) for p in ((dx, dy), (dx + w, dy), (dx, dy + h)))
    return u[0] - o[0], u[1] - o[1], v[0] - o[0], v[1] - o[1], o[0], o[1]


def stamp_matrix(box, rotation, x, y, w, ratio):
    """Where a picture goes on the page. x, y (from the top left) and w are parts of the page as
    it is seen; ratio is width / height of the picture."""
    sw, sh = _seen(box, rotation)
    iw = max(0.01, min(1.0, w)) * sw
    ih = iw / ratio
    if ih > sh:
        iw, ih = sh * ratio, sh
    dx = max(0.0, min(x * sw, sw - iw))
    dy = max(0.0, min(sh - y * sh - ih, sh - ih))             # from the bottom
    return _matrix(box, rotation, dx, dy, iw, ih)


# ---------- text and highlighter ----------
FONTS = {                         # family -> plain, bold, italic, both: built into every PDF reader
    "sans": ("Helvetica", "Helvetica-Bold", "Helvetica-Oblique", "Helvetica-BoldOblique"),
    "serif": ("Times-Roman", "Times-Bold", "Times-Italic", "Times-BoldItalic"),
    "mono": ("Courier", "Courier-Bold", "Courier-Oblique", "Courier-BoldOblique"),
}
LINE = 1.2                        # height of a line, in letter sizes


def _rgb(color):
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", str(color)):
        raise ValueError("Unknown color.")
    return " ".join("%.3f" % (int(color[i:i + 2], 16) / 255) for i in (1, 3, 5))


def _nums(values):
    return " ".join("%.4f" % n for n in values)


def _text_ops(box, rotation, item, font):
    """item["y"] is the bottom line of the letters of the first line of text."""
    sw, sh = _seen(box, rotation)
    size = float(item["size"])
    out = ["BT", _rgb(item["color"]) + " rg", "%s %.3f Tf" % (font, size)]
    for n, line in enumerate(item["text"].split("\n")):
        try:
            data = line.encode("cp1252")
        except UnicodeEncodeError:
            raise ValueError("Some letters cannot be written in this PDF.")
        m = _matrix(box, rotation, item["x"] * sw, sh - item["y"] * sh - n * size * LINE, 1, 1)
        out.append("%s Tm <%s> Tj" % (_nums(m), data.hex()))
    return "\n".join(out + ["ET"])


def _pen_ops(box, rotation, item):
    """A line drawn by hand. item["pts"] are parts of its own box (x, y, w, h), like on the screen,
    and the curve is the same one: through the middles, bent by the points."""
    sw, sh = _seen(box, rotation)
    pts = [to_page(box, rotation, (item["x"] + px * item["w"]) * sw, sh - (item["y"] + py * item["h"]) * sh)
           for px, py in item["pts"]]
    if not pts:
        raise ValueError("An empty drawing.")
    at = pts[0]
    out = ["1 J 1 j %.3f w %s RG" % (float(item["size"]), _rgb(item["color"])), "%s m" % _nums(at)]
    for bend, after in zip(pts[1:], pts[2:]):
        to = ((bend[0] + after[0]) / 2, (bend[1] + after[1]) / 2)
        out.append("%s c" % _nums([p + (q - p) * 2 / 3 for end in (at, to) for p, q in zip(end, bend)] + list(to)))
        at = to
    return "\n".join(out + ["%s l S" % _nums(pts[-1])])


def _draw(writer, page, group, name, ref, ops):
    """Draw on top of the page. The old drawing is wrapped so it cannot move the new one.
    ref is what `name` stands for in the page's list of fonts, pictures and so on."""
    resources = page.get("/Resources")
    resources = DictionaryObject(resources.get_object()) if resources is not None else DictionaryObject()
    known = resources.get(group)
    known = DictionaryObject(known.get_object()) if known is not None else DictionaryObject()
    known[NameObject(name)] = ref
    resources[NameObject(group)] = known                     # own copies: pages often share these
    page[NameObject("/Resources")] = resources

    old = page.raw_get("/Contents") if "/Contents" in page else None
    if old is None:
        parts = []
    elif isinstance(old.get_object(), ArrayObject):
        parts = list(old.get_object())
    else:
        parts = [old]
    draw = "\nQ\nq\n%s\nQ\n" % ops
    page[NameObject("/Contents")] = ArrayObject(
        [_put(writer, _stream(b"q\n", {}))] + parts + [_put(writer, _stream(draw.encode("ascii"), {}))])


def _add_items(writer, pages, items):
    """Signatures, logos, texts, highlights and drawings, in the order they were added."""
    for n, item in enumerate(items):
        kind, name = item.get("kind", "image"), "/Digimo%d" % n
        if kind == "text":
            group = "/Font"
            face = FONTS.get(item.get("font"), FONTS["sans"])[bool(item.get("bold")) + 2 * bool(item.get("italic"))]
            ref = _put(writer, DictionaryObject({
                NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/" + face), NameObject("/Encoding"): NameObject("/WinAnsiEncoding")}))
        elif kind in ("mark", "pen"):
            group = "/ExtGState"
            blend = "/Multiply" if kind == "mark" else "/Normal"
            ref = _put(writer, DictionaryObject({NameObject("/BM"): NameObject(blend)}))
        else:
            group, ref = "/XObject", _stamp_image(writer, item["image"])
        for at, original in enumerate(pages):
            if item.get("page") is not None and item["page"] != original:
                continue
            page = writer.pages[at]
            b, turn = page.cropbox, page.rotation
            box = tuple(float(v) for v in (b.left, b.bottom, b.right, b.top))
            if kind == "text":
                ops = _text_ops(box, turn, item, name)
            elif kind == "pen":
                ops = "%s gs\n%s" % (name, _pen_ops(box, turn, item))
            else:
                sw, sh = _seen(box, turn)
                ratio = item["w"] * sw / (item["h"] * sh) if kind == "mark" else item["image"].width / item["image"].height
                m = _nums(stamp_matrix(box, turn, float(item["x"]), float(item["y"]), float(item["w"]), ratio))
                ops = "%s gs %s rg %s cm 0 0 1 1 re f" % (name, _rgb(item["color"]), m) if kind == "mark" \
                    else "%s cm %s Do" % (m, name)
            _draw(writer, page, group, name, ref, ops)


# ---------- text that is already in the PDF ----------
def _address(pointer):
    return ctypes.cast(pointer, ctypes.c_void_p).value


NOT_EDITABLE = "This text cannot be edited."
SHOWS = (b"Tj", b"TJ", b"'", b'"')                 # the PDF instructions that write letters
MOVES = (b"Tm", b"Td", b"TD", b"T*", b"BT", b"ET", b"'", b'"')


def _shows(operations):
    """[(place in the list, run), ...] for every instruction that writes letters. Instructions in
    one run follow on from each other, so they can only be removed together."""
    out, run = [], 0
    for at, (operands, name) in enumerate(operations):
        run += name in MOVES
        if name in SHOWS:
            shown = operands[0] if name == b"TJ" else operands[-1:]
            if any(isinstance(s, (bytes, str)) and len(s) for s in shown):
                out.append((at, run))
    return out


def _remove_shows(writer, page, numbers):
    """Take these text instructions (counted from 0) out of the page; all others stay as they are."""
    content = ContentStream(page["/Contents"].get_object(), writer, "bytes")
    operations = content.operations
    gone = {at for n, (at, _) in enumerate(_shows(operations)) if n in numbers}
    out, marked = [], []
    for at, (operands, name) in enumerate(operations):
        if name in (b"BDC", b"BMC"):
            marked.append(operands)
        elif name == b"EMC" and marked:
            marked.pop()
        if at not in gone:
            out.append((operands, name))
            continue
        for m in marked:                                      # some PDFs keep a hidden copy of the words
            if len(m) > 1 and isinstance(m[1], DictionaryObject):
                for key in ("/ActualText", "/Alt", "/E"):
                    m[1].pop(NameObject(key), None)
        if name == b'"':
            out += [([operands[0]], b"Tw"), ([operands[1]], b"Tc")]
        if name in (b"'", b'"'):
            out.append(([], b"T*"))
    content.operations = out
    page[NameObject("/Contents")] = _put(writer, _stream(content.get_data(), {}).flate_encode())


def _differs(a, b, boxes):
    """Does anything look different outside these boxes? A check before an edit is accepted."""
    pics = [p.render(scale=1).to_pil().convert("L") for p in (a, b)]
    if pics[0].size != pics[1].size:
        return True
    w, h = pics[0].size
    for pic in pics:
        for l, t, bw, bh in boxes:
            pad = 3 + bh * h * 0.35                          # accents and tails can stick out a little
            ImageDraw.Draw(pic).rectangle((l * w - pad, t * h - pad, (l + bw) * w + pad, (t + bh) * h + pad), fill=0)
    return ImageChops.difference(*pics).point(lambda v: 255 if v > 60 else 0).histogram()[255] > 12


def _find_line(page, runs, box, rotation, fx, fy):
    """The line of text at a point of the page (parts from the top left). Returns what the window
    needs to write it again, and the numbers of its text instructions. None when there is no text.
    runs: the run of every text instruction on the page."""
    sw, sh = _seen(box, rotation)
    tp = page.get_textpage()
    try:
        px, py = to_page(box, rotation, fx * sw, (1 - fy) * sh)
        hit = tp.get_index(px, py, 6, 6)
        total = tp.count_chars()
        if hit is None or hit < 0 or hit >= total:
            return None

        def info(i):
            m, x, y = raw.FS_MATRIX(), ctypes.c_double(), ctypes.c_double()
            raw.FPDFText_GetMatrix(tp, i, m)
            raw.FPDFText_GetCharOrigin(tp, i, x, y)
            o = to_seen(box, rotation, x.value, y.value)
            u = to_seen(box, rotation, x.value + m.a, y.value + m.b)
            size = raw.FPDFText_GetFontSize(tp, i) * math.hypot(m.c, m.d)
            return o, ((u[0] - o[0]) * sw, (o[1] - u[1]) * sh), size

        def made_up(i):                                       # spaces and line ends pdfium adds itself
            return raw.FPDFText_IsGenerated(tp, i) == 1

        def owner(i):
            return None if made_up(i) else _address(raw.FPDFText_GetTextObject(tp, i))

        def seen_box(i):
            l, b, r, t = tp.get_charbox(i, loose=True)
            p, q = to_seen(box, rotation, l, b), to_seen(box, rotation, r, t)
            return min(p[0], q[0]), min(p[1], q[1]), max(p[0], q[0]), max(p[1], q[1])

        if made_up(hit):
            return None
        base, way, size = info(hit)
        if way[0] <= 0 or abs(way[1]) > 0.02 * way[0] or size <= 0:
            raise ValueError("Slanted or turned text cannot be edited.")
        first = last = hit
        for step in (-1, 1):                                  # walk to both ends of the line
            i, edge = hit, seen_box(hit)
            while 0 <= i + step < total:
                i += step
                if made_up(i):
                    continue
                here = seen_box(i)
                gap = (here[0] - edge[2] if step > 0 else edge[0] - here[2]) * sw
                if abs(info(i)[0][1] - base[1]) * sh > 0.3 * size or not -size < gap < size:
                    break
                edge = here
                first, last = min(first, i), max(last, i)
        order = {_address(o.raw): n for n, o in
                 enumerate(page.get_objects(filter=[raw.FPDF_PAGEOBJ_TEXT], max_depth=1))}
        owners = {owner(i) for i in range(first, last + 1)} - {None}
        if len(order) != len(runs) or not owners <= set(order):
            raise ValueError(NOT_EDITABLE)
        whole = {runs[order[o]] for o in owners}
        owners = {o for o, n in order.items() if runs[n] in whole}
        mine = [i for i in range(total) if owner(i) in owners]        # always whole objects
        first, last = mine[0], mine[-1]
        if any(owner(i) not in owners | {None} for i in range(first, last + 1)):
            raise ValueError(NOT_EDITABLE)

        text = "".join(chr(raw.FPDFText_GetUnicode(tp, i)) for i in range(first, last + 1))
        text = re.sub(r"[\x00-\x1f\ufffe\uffff]+", " ", text).strip()
        boxes = [seen_box(i) for i in mine]
        l, t, r, b = min(x[0] for x in boxes), min(x[1] for x in boxes), max(x[2] for x in boxes), max(x[3] for x in boxes)
        c = [ctypes.c_uint() for _ in range(4)]
        raw.FPDFText_GetFillColor(tp, hit, *c)
        buf, flags = ctypes.create_string_buffer(256), ctypes.c_int()
        raw.FPDFText_GetFontInfo(tp, hit, buf, 256, flags)
        font = buf.value.decode("utf-8", "replace").lower()
        spot = seen_box(hit)
        return {"text": text, "x": info(mine[0])[0][0], "y": base[1], "size": round(size, 2),
                "box": [l, t, r - l, b - t], "at": [(spot[0] + spot[2]) / 2, (spot[1] + spot[3]) / 2],
                "color": "#%02x%02x%02x" % tuple(v.value for v in c[:3]),
                "font": "mono" if re.search("cour|mono|consol", font) else
                "serif" if re.search("times|serif|roman|georgia|garamond|cambria|minion", font) and "sans" not in font else "sans",
                "bold": bool(re.search("bold|black|heavy", font)), "italic": bool(re.search("ital|obli", font))}, {order[o] for o in owners}
    finally:
        tp.close()


# ---------- form fields ----------
def _inherited(field, key):
    while field is not None:
        if key in field:
            return field[key]
        field = field["/Parent"].get_object() if "/Parent" in field else None
    return None


def _field_name(field):
    parts = []
    while field is not None:
        if "/T" in field:
            parts.insert(0, str(field["/T"]))
        field = field["/Parent"].get_object() if "/Parent" in field else None
    return ".".join(parts)


def _field(note, box, rotation):
    """One box of a form, for the window. None for the ones that cannot be filled in."""
    kind, flags = _name(_inherited(note, "/FT")), int(_inherited(note, "/Ff") or 0)
    name = _field_name(note)
    if note.get("/Subtype") != "/Widget" or not name or flags & 1 or int(note.get("/F", 0)) & 2:
        return None                                           # read-only and hidden ones stay as they are
    x0, y0, x1, y1 = (float(v) for v in note["/Rect"])
    p, q = to_seen(box, rotation, x0, y0), to_seen(box, rotation, x1, y1)
    value = _inherited(note, "/V")
    out = {"name": name, "tip": str(_inherited(note, "/TU") or ""), "value": "",
           "box": [min(p[0], q[0]), min(p[1], q[1]), abs(p[0] - q[0]), abs(p[1] - q[1])]}
    if kind == "/Tx":
        if flags & (1 << 13):                                 # password
            return None
        return dict(out, kind="text", value=str(value or ""), lines=bool(flags & (1 << 12)),
                    max=int(_inherited(note, "/MaxLen") or 0))
    if kind == "/Btn" and not flags & (1 << 16):              # not a push button
        looks = note.get("/AP", {}).get("/N", {})
        on = [k for k in looks if k != "/Off"] if not isinstance(looks, StreamObject) else []
        if not on:
            return None
        return dict(out, kind="radio" if flags & (1 << 15) else "check", on=str(on[0]),
                    value=str(on[0]) if _name(value) == on[0] else "")
    if kind == "/Ch":
        options = [[str(o[0]), str(o[1])] if isinstance(o, ArrayObject) else [str(o), str(o)]
                   for o in (_inherited(note, "/Opt") or [])]
        if isinstance(value, ArrayObject):
            value = value[0] if value else ""
        return dict(out, kind="choice", value=str(value or ""), options=options)
    return None


# ---------- the open file ----------
class Pdf:
    def __init__(self, path):
        with open(path, "rb") as f:
            self.data = f.read()
        self.disk = self.data                                 # what the file holds now: Save changes it
        self.base = self.data                                 # the same, without the texts being edited
        self.path = path
        self.stem = os.path.splitext(os.path.basename(path))[0]
        self.reader = PdfReader(io.BytesIO(self.data), strict=False)
        if self.reader.is_encrypted:
            raise ValueError("This PDF is protected with a password. Save a copy without the password first.")
        with _pdfium:
            self.source = self.doc = pypdfium2.PdfDocument(self.data)     # doc is what is shown
            self.gone = {}                                   # page -> text instructions taken out of doc
            try:
                self.sizes = [tuple(self.doc.get_page_size(i)) for i in range(len(self.doc))]
            except Exception:
                self.doc.close()
                raise
        if not self.sizes or len(self.sizes) != len(self.reader.pages):
            self.close()
            raise ValueError("This PDF is damaged and cannot be edited.")

    @property
    def form(self):
        """Does this PDF have boxes to fill in?"""
        try:
            return bool(self.reader.trailer["/Root"]["/AcroForm"]["/Fields"])
        except (KeyError, TypeError):
            return False

    @property
    def signed(self):
        """True when it carries a certified digital signature, which any new copy loses."""
        form = self.reader.trailer["/Root"].get("/AcroForm")
        return bool(form is not None and int(form.get_object().get("/SigFlags", 0) or 0) & 1)

    def close(self):
        with _pdfium:
            if self.doc is not None:
                if self.doc is not self.source:
                    self.source.close()
                self.doc.close()
                self.doc = self.source = None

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

    def _shape(self, index):
        page = self.reader.pages[index]
        b = page.cropbox
        return tuple(float(v) for v in (b.left, b.bottom, b.right, b.top)), page.rotation

    def line(self, index, x, y):
        """The line of text at this spot, ready to be written again, or None."""
        with _pdfium:
            found = self._find(index, x, y)
            return found[0] if found and not found[1] & self.gone.get(index, set()) else None

    def _find(self, index, x, y):
        content = self.reader.pages[index].get("/Contents")
        if content is None:
            return None
        runs = [run for _, run in _shows(ContentStream(content.get_object(), self.reader, "bytes").operations)]
        page = self.source[index]
        try:
            return _find_line(page, runs, *self._shape(index), x, y)
        finally:
            page.close()

    def take_out(self, spots):
        """Really remove these lines, [[page, x, y], ...]; an empty list brings all of them back."""
        with _pdfium:
            lines = {}
            for index, x, y in spots:
                found = self._find(index, x, y)
                if found:
                    lines.setdefault(index, []).append(found)
            base = self.data
            if lines:
                writer = PdfWriter(clone_from=PdfReader(io.BytesIO(self.data), strict=False))
                for index, found in lines.items():
                    _remove_shows(writer, writer.pages[index], set().union(*(f[1] for f in found)))
                writer.compress_identical_objects(remove_duplicates=False, remove_unreferenced=True)
                out = io.BytesIO()
                writer.write(out)
                base = out.getvalue()
            doc = pypdfium2.PdfDocument(base)
            try:
                for index, found in lines.items():
                    if _differs(self.source[index], doc[index], [f[0]["box"] for f in found]):
                        raise ValueError(NOT_EDITABLE)
            except Exception:
                doc.close()
                raise
            if self.doc is not self.source:
                self.doc.close()
            self.doc, self.base = doc, base
            self.gone = {index: set().union(*(f[1] for f in found)) for index, found in lines.items()}

    def fields(self, index):
        """The boxes of a form on this page."""
        out = []
        for note in self.reader.pages[index].get("/Annots") or []:
            try:
                field = _field(note.get_object(), *self._shape(index))
            except Exception:
                field = None                                  # a broken box must not block the others
            if field:
                out.append(field)
        return out

    def build(self, pages=None, items=(), level=None, values=None):
        """The new file as bytes. pages: page numbers from 0, in order (None = all).
        items: signatures and logos {"image": Pillow picture, "x", "y", "w"}, texts {"kind": "text",
        "text", "x", "y", "size", "color"}, highlights {"kind": "mark", "x", "y", "w", "h", "color"}
        and drawings {"kind": "pen", the same and "size", "pts"}, each with "page": a number, or None for every page.
        values: what to fill in on a form, {name of the box: text}."""
        count = len(self.sizes)
        pages = list(range(count)) if pages is None else [int(p) for p in pages]
        if not pages:
            raise ValueError("No pages are left. Keep at least one.")
        if any(p < 0 or p >= count for p in pages):
            raise ValueError("That page does not exist.")
        if pages == list(range(count)):
            writer = PdfWriter(clone_from=PdfReader(io.BytesIO(self.base), strict=False))
        else:
            writer = PdfWriter()                              # a fresh file: removed pages are truly gone
            writer.append(PdfReader(io.BytesIO(self.base), strict=False), pages=pages, import_outline=False)
        if values:
            plain = all(v.encode("cp1252", "ignore").decode("cp1252") == v for v in values.values())
            # Some forms leave it to the reader to draw the values. Without that mark, boxes that were
            # already filled in would look empty in the new file.
            asked = bool(self.reader.trailer["/Root"].get("/AcroForm", {}).get("/NeedAppearances", False))
            writer.update_page_form_field_values(list(writer.pages), values, auto_regenerate=asked or not plain)
        if level in LEVELS:
            _shrink(writer, level)
        _add_items(writer, pages, items)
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


def picture_from_url(url, trim=True):
    """A drawing arrives from the window as a PNG data URL. trim cuts the empty edge off."""
    m = re.match(r"data:image/png;base64,(.+)$", str(url), re.S)
    if not m:
        raise ValueError("The signature could not be read.")
    img = Image.open(io.BytesIO(base64.b64decode(m.group(1)))).convert("RGBA")
    box = img.getchannel("A").getbbox()
    if not box:
        raise ValueError("Draw your signature first.")
    return img.crop(box) if trim else img
