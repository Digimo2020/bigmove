"""Screen capture for Digimo Toolbox: take a picture of the screen, save it as a PNG
in the capture folder, and put it on the clipboard.

Plain Python plus Pillow, no window code. It sets no hotkeys and never watches the
Print Screen key or the clipboard, so other screenshot tools (like Lightshot) keep working.
"""
import io
import os
import subprocess
import sys
import time
from datetime import datetime

from PIL import ImageGrab

FOLDER_NAME = "Digimo Toolbox Captures"


def pictures_folder():
    """The user's Pictures folder, also when Windows has moved it (for example to OneDrive)."""
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes
            from uuid import UUID

            class GUID(ctypes.Structure):
                _fields_ = [("data", ctypes.c_ubyte * 16)]

            pictures = GUID()
            pictures.data[:] = UUID("{33E28130-4E1E-4676-835A-98395C3BC3BB}").bytes_le
            out = ctypes.c_wchar_p()
            shell32 = ctypes.windll.shell32
            shell32.SHGetKnownFolderPath.argtypes = [ctypes.POINTER(GUID), wintypes.DWORD,
                                                     wintypes.HANDLE, ctypes.POINTER(ctypes.c_wchar_p)]
            if shell32.SHGetKnownFolderPath(ctypes.byref(pictures), 0, None, ctypes.byref(out)) == 0:
                path = out.value
                ctypes.windll.ole32.CoTaskMemFree(out)
                if path:
                    return path
        except Exception:
            pass
    return os.path.join(os.path.expanduser("~"), "Pictures")


def default_folder():
    return os.path.join(pictures_folder(), FOLDER_NAME)


def new_file_name(folder, when=None):
    """'Capture 2026-12-22 10-41-05.png'; adds ' (2)', ' (3)'... if that name is taken."""
    stamp = (when or datetime.now()).strftime("%Y-%m-%d %H-%M-%S")
    name, n = "Capture %s.png" % stamp, 2
    while os.path.exists(os.path.join(folder, name)):
        name = "Capture %s (%d).png" % (stamp, n)
        n += 1
    return os.path.join(folder, name)


def grab_full_screen():
    """A picture of every screen together, at full resolution."""
    if sys.platform == "win32":
        return ImageGrab.grab(all_screens=True)
    return ImageGrab.grab()


def save(img, folder=None, when=None):
    folder = folder or default_folder()
    os.makedirs(folder, exist_ok=True)
    path = new_file_name(folder, when)
    img.save(path, "PNG")
    return path


# --- clipboard --------------------------------------------------------------

def _open_clipboard_win(user32, tries=20):
    """Another program may hold the clipboard for a moment: try again for about a second."""
    for _ in range(tries):
        if user32.OpenClipboard(None):
            return True
        time.sleep(0.05)
    return False


def _copy_win(img):
    import ctypes
    from ctypes import wintypes

    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalFree.argtypes = [wintypes.HGLOBAL]
    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    user32.SetClipboardData.restype = wintypes.HANDLE
    user32.RegisterClipboardFormatW.argtypes = [wintypes.LPCWSTR]
    user32.RegisterClipboardFormatW.restype = wintypes.UINT

    bmp = io.BytesIO()
    img.convert("RGB").save(bmp, "BMP")
    dib = bmp.getvalue()[14:]                  # a DIB is a BMP file without its 14-byte header
    png = io.BytesIO()
    img.save(png, "PNG")
    formats = [(8, dib), (user32.RegisterClipboardFormatW("PNG"), png.getvalue())]   # 8 = CF_DIB

    if not _open_clipboard_win(user32):
        raise OSError("the clipboard is busy in another program")
    try:
        user32.EmptyClipboard()
        for fmt, data in formats:
            h = kernel32.GlobalAlloc(0x0002, len(data))        # GMEM_MOVEABLE
            if not h:
                raise MemoryError("not enough memory for the clipboard")
            p = kernel32.GlobalLock(h)
            ctypes.memmove(p, data, len(data))
            kernel32.GlobalUnlock(h)
            if not user32.SetClipboardData(fmt, h):
                kernel32.GlobalFree(h)                         # Windows owns it only on success
                raise OSError("Windows refused the picture for the clipboard")
    finally:
        user32.CloseClipboard()


def _copy_mac(path):
    script = 'set the clipboard to (read (POSIX file "%s") as «class PNGf»)' % path.replace('"', '\\"')
    subprocess.run(["osascript", "-e", script], check=True, capture_output=True)


def copy_to_clipboard(img, path=None):
    """Put the picture on the clipboard, ready to paste. On Mac it needs the saved file."""
    if sys.platform == "win32":
        _copy_win(img)
    elif sys.platform == "darwin" and path:
        _copy_mac(path)
    else:
        raise OSError("copying pictures is not supported on this system")


# --- the whole job ----------------------------------------------------------

def keep(img, folder=None, clipboard=True):
    """Save the picture, then copy it. Saving comes first, so a busy clipboard never
    loses the picture. Returns what happened, in plain words for the window."""
    path = save(img, folder)
    result = {"path": path, "width": img.width, "height": img.height, "copied": False,
              "error": None, "cancelled": False}
    if clipboard:
        try:
            copy_to_clipboard(img, path)
            result["copied"] = True
        except Exception as e:
            result["error"] = "Saved, but not copied: %s" % e
    return result


def capture_full_screen(folder=None, clipboard=True):
    """Take a picture of the whole screen, save it and copy it."""
    return keep(grab_full_screen(), folder, clipboard)


def crop(img, box):
    """Cut the chosen box out of the whole-screen picture, kept inside the picture."""
    l, t, r, b = box
    l, t = max(0, int(l)), max(0, int(t))
    r, b = min(img.width, int(r)), min(img.height, int(b))
    if r - l < 1 or b - t < 1:
        raise ValueError("the box is empty")
    return img.crop((l, t, r, b))


def select_area_default(img, notes=False):
    """The select screen for this system. Returns (l, t, r, b), or None when cancelled.
    With notes=True it returns {"box": (l, t, r, b), "overlay": picture or None}."""
    if sys.platform == "win32":
        import area_win
        return area_win.select_area_own_thread(img, notes)
    raise OSError("select area is not supported on this system yet")


def add_notes(pic, overlay):
    """Put the see-through notes picture on top of the cut-out picture (same size)."""
    from PIL import Image
    if overlay is None:
        return pic
    base = pic.convert("RGBA")
    if overlay.size != base.size:
        canvas = Image.new("RGBA", base.size, (0, 0, 0, 0))
        canvas.paste(overlay, (0, 0))
        overlay = canvas
    return Image.alpha_composite(base, overlay).convert("RGB")


def _capture_area_mac(folder, clipboard):
    """On a Mac the system's own select tool does the job (same as Cmd+Shift+4)."""
    import tempfile
    from PIL import Image
    tmp = os.path.join(tempfile.mkdtemp(), "area.png")
    subprocess.run(["screencapture", "-i", "-x", tmp], check=False)
    if not os.path.isfile(tmp):
        return {"path": None, "cancelled": True, "copied": False, "error": None}
    with Image.open(tmp) as img:
        img.load()
        return keep(img.copy(), folder, clipboard)


def capture_area(folder=None, clipboard=True, select=None, notes=False):
    """Freeze the screen, let the user drag a box (and, with notes on, mark it), then save
    and copy only that part. Returns the same as capture_full_screen, or
    {"cancelled": True} when cancelled."""
    if select is None and sys.platform == "darwin":
        return _capture_area_mac(folder, clipboard)
    img = grab_full_screen()
    chosen = select(img) if select else select_area_default(img, notes)
    overlay = None
    if isinstance(chosen, dict):
        chosen, overlay = chosen.get("box"), chosen.get("overlay")
    if not chosen:
        return {"path": None, "cancelled": True, "copied": False, "error": None}
    return keep(add_notes(crop(img, chosen), overlay), folder, clipboard)


def recent(folder=None, count=8):
    """The newest pictures in the capture folder, newest first: [{path, name, when}]."""
    folder = folder or default_folder()
    try:
        names = [n for n in os.listdir(folder) if n.lower().endswith(".png")]
    except OSError:
        return []
    items = []
    for n in names:
        p = os.path.join(folder, n)
        try:
            items.append({"path": p, "name": n, "when": os.path.getmtime(p)})
        except OSError:
            pass
    items.sort(key=lambda x: x["when"], reverse=True)
    return items[:count]


_thumbs = {}


def thumbnail(path, width=320):
    """A small JPEG of a picture as a data: link the window can show. Kept in memory."""
    import base64
    import io
    try:
        key = (path, os.path.getmtime(path), width)
    except OSError:
        return None
    if key not in _thumbs:
        from PIL import Image, ImageOps
        try:
            with Image.open(path) as im:
                im = ImageOps.exif_transpose(im).convert("RGB")      # phone photos: turn them upright
                im.thumbnail((width, width * 2))
                buf = io.BytesIO()
                im.save(buf, "JPEG", quality=82)
        except OSError:
            return None
        if len(_thumbs) > 64:
            _thumbs.clear()
        _thumbs[key] = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
    return _thumbs[key]


def copy_text(text):
    """Put plain text on the clipboard (used by the Color picker). Returns None or an error."""
    if sys.platform == "darwin":
        try:
            subprocess.run(["pbcopy"], input=text.encode("utf-8"), check=True, timeout=5)
            return None
        except (OSError, subprocess.SubprocessError) as e:
            return str(e)
    if sys.platform != "win32":
        return "copying is not supported on this system yet"
    import ctypes
    from ctypes import wintypes
    u32, k32 = ctypes.windll.user32, ctypes.windll.kernel32
    k32.GlobalAlloc.restype = wintypes.HGLOBAL
    k32.GlobalLock.restype = ctypes.c_void_p
    k32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    k32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    u32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    data = (text + "\0").encode("utf-16-le")
    if not _open_clipboard_win(u32):
        return "the clipboard is busy"
    try:
        u32.EmptyClipboard()
        h = k32.GlobalAlloc(0x0002, len(data))          # GMEM_MOVEABLE
        p = k32.GlobalLock(h)
        ctypes.memmove(p, data, len(data))
        k32.GlobalUnlock(h)
        if not u32.SetClipboardData(13, h):              # CF_UNICODETEXT
            return "could not copy"
        return None
    finally:
        u32.CloseClipboard()
