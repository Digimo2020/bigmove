"""The Image tool: open a picture, crop it, resize it, and save it as PNG, JPG or WebP.
Plain Pillow, no window code. Every save makes a NEW file; nothing is ever overwritten.
"""
import base64
import io
import os
from datetime import datetime

from PIL import Image, ImageOps

# id -> (Pillow name, extension, label shown to the user)
FORMATS = {
    "png": ("PNG", ".png", "PNG"),
    "jpg": ("JPEG", ".jpg", "JPG"),
    "webp": ("WEBP", ".webp", "WebP"),
}
PICTURE_TYPES = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tif", ".tiff", ".ico")
MAX_SIDE = 16000            # larger than this is refused (memory)
PREVIEW_SIDE = 1400         # the picture shown in the window is made this small
ESTIMATE_PIXELS = 24_000_000  # bigger results are not test-encoded just to guess the file size


def is_picture_name(name):
    return os.path.splitext(str(name))[1].lower() in PICTURE_TYPES


def clean(img):
    """Bring any mode to RGB or RGBA, the two the tool works in."""
    if img.mode in ("RGB", "RGBA"):
        return img
    if img.mode == "P":
        return img.convert("RGBA" if "transparency" in img.info else "RGB")
    if img.mode in ("LA", "PA"):
        return img.convert("RGBA")
    if img.mode.startswith("I") or img.mode == "F":          # 16 bit grey
        try:
            return img.point(lambda v: v / 256).convert("L").convert("RGB")
        except Exception:
            return img.convert("RGB")
    return img.convert("RGB")                                  # L, 1, CMYK, YCbCr, ...


def has_alpha(img):
    return img.mode == "RGBA" and img.getchannel("A").getextrema()[0] < 255


def load(path):
    """Open a picture file. Phone photos are turned upright (EXIF). Animated files give
    their first picture. Returns (Pillow image, format name, file size in bytes)."""
    with Image.open(path) as im:
        fmt = im.format or os.path.splitext(path)[1].lstrip(".").upper()
        im.load()
        img = ImageOps.exif_transpose(im)
        img = clean(img.copy())
    return img, fmt, os.path.getsize(path)


def preview(img, max_side=PREVIEW_SIDE):
    """A small copy as a data URL, for the window. Pictures with see-through parts stay PNG."""
    w, h = img.size
    scale = min(1.0, max_side / float(max(w, h)))
    p = img.resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.LANCZOS) if scale < 1 else img
    buf = io.BytesIO()
    if has_alpha(p):
        p.save(buf, "PNG")
        mime = "image/png"
    else:
        p.convert("RGB").save(buf, "JPEG", quality=85)
        mime = "image/jpeg"
    return "data:%s;base64,%s" % (mime, base64.b64encode(buf.getvalue()).decode("ascii"))


def clamp_box(box, size):
    """(l, t, r, b) kept inside the picture and made whole numbers."""
    l, t, r, b = (int(round(v)) for v in box)
    w, h = size
    l, r = sorted((max(0, min(w, l)), max(0, min(w, r))))
    t, b = sorted((max(0, min(h, t)), max(0, min(h, b))))
    return l, t, r, b


def target_size(size, resize):
    """The size after resizing. resize is None, {"mode": "percent", "percent": 50}
    or {"mode": "size", "w": 800, "h": 450, "keep": True}. With keep and only one side
    given, the other follows the picture's shape."""
    w, h = size
    if not resize:
        return w, h
    mode = resize.get("mode")
    if mode == "percent":
        p = resize.get("percent")
        p = 100.0 if p in (None, "") else float(p)
        if p <= 0:
            raise ValueError("The percent must be more than 0.")
        nw, nh = round(w * p / 100.0), round(h * p / 100.0)
    elif mode == "size":
        tw, th = resize.get("w"), resize.get("h")
        tw = int(tw) if tw not in (None, "", 0) else None
        th = int(th) if th not in (None, "", 0) else None
        if resize.get("keep", True):
            if tw and not th:
                th = round(h * tw / float(w))
            elif th and not tw:
                tw = round(w * th / float(h))
        nw, nh = tw or w, th or h
    else:
        return w, h
    nw, nh = max(1, int(nw)), max(1, int(nh))
    if max(nw, nh) > MAX_SIDE:
        raise ValueError("That is too big. The longest side can be %d pixels at most." % MAX_SIDE)
    return nw, nh


def render(img, crop=None, resize=None):
    """Crop first, then resize. Returns a new picture (or the same one if nothing changes)."""
    if crop:
        l, t, r, b = clamp_box(crop, img.size)
        if r - l < 1 or b - t < 1:
            raise ValueError("The crop box is empty.")
        if (l, t, r, b) != (0, 0, img.width, img.height):
            img = img.crop((l, t, r, b))
    size = target_size(img.size, resize)
    if size != img.size:
        img = img.resize(size, Image.LANCZOS)
    return img


def flatten(img, background=(255, 255, 255)):
    """JPG cannot be see-through: put the picture on white."""
    if img.mode != "RGBA":
        return img.convert("RGB")
    bg = Image.new("RGB", img.size, background)
    bg.paste(img, mask=img.getchannel("A"))
    return bg


def encode(img, fmt, quality=90):
    """The picture as file bytes. fmt is "png", "jpg" or "webp"."""
    if fmt not in FORMATS:
        raise ValueError("Unknown type: %s" % fmt)
    name = FORMATS[fmt][0]
    q = max(1, min(100, int(quality)))
    buf = io.BytesIO()
    if name == "JPEG":
        flatten(img).save(buf, "JPEG", quality=q, optimize=True)
    elif name == "WEBP":
        img.save(buf, "WEBP", quality=q, method=4)
    else:
        img.save(buf, "PNG")
    return buf.getvalue()


def estimate(img, fmt, quality=90):
    """About how big the file will be, found by really encoding it. None for huge pictures."""
    if img.width * img.height > ESTIMATE_PIXELS:
        return None
    return len(encode(img, fmt, quality))


def stamp_name(when=None):
    return "Pasted image " + (when or datetime.now()).strftime("%Y-%m-%d %H-%M-%S")


def write_new(data, folder, stem, ext):
    """Write the bytes as a NEW file called "<stem><ext>", or "<stem> (2)<ext>" and so on if that
    name is taken. The file is created exclusively, so nothing can be overwritten."""
    os.makedirs(folder, exist_ok=True)
    n = 1
    while True:
        path = os.path.join(folder, "%s%s%s" % (stem, "" if n == 1 else " (%d)" % n, ext))
        try:
            with open(path, "xb") as f:
                f.write(data)
            return path
        except FileExistsError:
            n += 1
            if n > 999:
                raise OSError("Too many files with the same name.")


def save_new(data, folder, stem, fmt):
    """Save an edited picture as "<stem>-edited.<ext>", never over another file."""
    return write_new(data, folder, stem + "-edited", FORMATS[fmt][1])


def human_size(n):
    if n is None:
        return ""
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return ("%d %s" % (n, unit)) if unit == "B" else ("%.1f %s" % (n, unit)).replace(".0 ", " ")
        n /= 1024.0
