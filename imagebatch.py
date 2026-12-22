"""Bulk convert for the Image tool: every picture in a folder (and its sub-folders) is
converted to PNG, JPG or WebP. Mixed picture types are fine.

Size, two choices only:
  keep  every picture keeps its own size
  fit   every picture is fitted INSIDE a width x height box. The shape is always kept:
        nothing is stretched, cropped or padded.

The results go into a NEW folder next to the chosen one ("<name>-converted"). Originals are
never changed, and nothing is ever overwritten or deleted. Plain Pillow, no window code.
"""
import os
import threading
import time

from PIL import Image

import imagetool

MAX_PROBLEMS = 200        # how many failed pictures are listed (the count is always exact)


# ---------- looking at the folder ----------
def scan(folder, subfolders=True):
    """The pictures inside a folder. Returns
    {"pictures": [(full path, path inside the folder)], "bytes": total size,
     "other": files that are not pictures, "folders": sub-folders seen}."""
    pictures, other, folders, total = [], 0, 0, 0
    for root, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if subfolders and not d.startswith("."))
        folders += len(dirs)
        for name in sorted(files):
            if name.startswith("."):
                continue
            full = os.path.join(root, name)
            if imagetool.is_picture_name(name):
                try:
                    total += os.path.getsize(full)
                except OSError:
                    pass
                pictures.append((full, os.path.relpath(full, folder)))
            else:
                other += 1
    return {"pictures": pictures, "bytes": total, "other": other, "folders": folders}


# ---------- sizes ----------
def fit_size(size, box_w=None, box_h=None, no_enlarge=True):
    """The size that fits INSIDE the box and keeps the shape. A missing side is not limited.
    With no_enlarge a small picture stays as it is."""
    w, h = size
    limits = []
    if box_w:
        limits.append(box_w / float(w))
    if box_h:
        limits.append(box_h / float(h))
    if not limits:
        return w, h
    scale = min(limits)
    if no_enlarge:
        scale = min(scale, 1.0)
    if scale == 1.0:
        return w, h
    return max(1, round(w * scale)), max(1, round(h * scale))


def clean_options(opts):
    """Check what the window sent and fill in the blanks. Raises ValueError with a plain message."""
    opts = opts or {}
    fmt = opts.get("format", "png")
    if fmt not in imagetool.FORMATS:
        raise ValueError("Choose PNG, JPG or WebP.")
    try:
        quality = max(1, min(100, int(opts.get("quality", 90))))
    except (TypeError, ValueError):
        quality = 90
    size = opts.get("size") or {}
    mode = size.get("mode", "keep")
    out = {"format": fmt, "quality": quality, "subfolders": bool(opts.get("subfolders", True)),
           "size": {"mode": "keep"}}
    if mode == "fit":
        def side(v):
            try:
                v = int(v)
            except (TypeError, ValueError):
                return None
            return v if v > 0 else None
        bw, bh = side(size.get("w")), side(size.get("h"))
        if not bw and not bh:
            raise ValueError("Type a width, a height, or both.")
        if max(bw or 0, bh or 0) > imagetool.MAX_SIDE:
            raise ValueError("That is too big. The longest side can be %d pixels at most." % imagetool.MAX_SIDE)
        out["size"] = {"mode": "fit", "w": bw, "h": bh, "no_enlarge": bool(size.get("no_enlarge", True))}
    elif mode != "keep":
        raise ValueError("Choose keep original size, or same size.")
    return out


# ---------- writing ----------
def make_out_dir(parent, name):
    """Make a NEW folder "<name>", or "<name> (2)" and so on. Never reuses an existing one."""
    n = 1
    while True:
        path = os.path.join(parent, name if n == 1 else "%s (%d)" % (name, n))
        try:
            os.mkdir(path)
            return path
        except FileExistsError:
            n += 1
            if n > 999:
                raise OSError("Too many folders with the same name.")


def write_new(data, folder, stem, ext):
    """Write the bytes as a NEW file "<stem><ext>", or "<stem> (2)<ext>" if the name is taken
    (for example a.png and a.jpg both becoming a.webp). Created exclusively: no overwriting."""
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


def convert_one(src, rel, out_dir, opts):
    """Convert one picture. Returns {"ok", "name", "bytes_in", "bytes_out", "width", "height", "error"}.
    A picture that cannot be read comes back with ok False; it never raises."""
    rec = {"ok": False, "name": rel, "bytes_in": 0, "bytes_out": 0, "width": 0, "height": 0, "error": ""}
    try:
        img, _fmt, rec["bytes_in"] = imagetool.load(src)
        size = opts["size"]
        if size["mode"] == "fit":
            target = fit_size(img.size, size["w"], size["h"], size["no_enlarge"])
            if target != img.size:
                img = img.resize(target, Image.LANCZOS)
        fmt = opts["format"]
        data = imagetool.encode(img, fmt, opts["quality"])
        stem = os.path.splitext(os.path.basename(rel))[0]
        sub = os.path.join(out_dir, os.path.dirname(rel))
        write_new(data, sub, stem, imagetool.FORMATS[fmt][1])
        rec.update(ok=True, bytes_out=len(data), width=img.width, height=img.height)
    except Exception as e:                       # a bad file must not stop the rest
        rec["error"] = _plain(e)
    return rec


def _plain(e):
    text = str(e).strip() or e.__class__.__name__
    if "cannot identify image file" in text:
        return "This is not a picture Pillow can read."
    return text[:160]


# ---------- running a whole folder in the background ----------
class Batch:
    """One folder convert at a time, on its own thread. status() is safe to call at any time."""

    def __init__(self):
        self._lock = threading.Lock()
        self._thread = None
        self._cancel = threading.Event()
        self._st = {"state": "idle"}

    def busy(self):
        t = self._thread
        return bool(t and t.is_alive())

    def start(self, folder, opts, parent=None, fallback_parent=None):
        """Scan the folder, make the new output folder and begin. Returns
        {"total", "other", "out_folder"}. Raises ValueError (plain message) when it cannot start."""
        if self.busy():
            raise ValueError("A folder is already being converted.")
        if not folder or not os.path.isdir(folder):
            raise ValueError("That folder is not there.")
        opts = clean_options(opts)
        found = scan(folder, opts["subfolders"])
        if not found["pictures"]:
            raise ValueError("There are no pictures in that folder.")
        norm = os.path.normpath(folder)
        name = (os.path.basename(norm) or "pictures") + "-converted"
        parent = parent or os.path.dirname(norm) or norm
        try:
            out_dir = make_out_dir(parent, name)
        except OSError:
            if not fallback_parent:
                raise ValueError("I cannot make a new folder next to that folder.")
            os.makedirs(fallback_parent, exist_ok=True)
            out_dir = make_out_dir(fallback_parent, name)
        self._cancel = threading.Event()
        st = {"state": "running", "total": len(found["pictures"]), "done": 0, "ok": 0, "failed": 0,
              "other": found["other"], "bytes_total": found["bytes"], "bytes_in": 0, "bytes_out": 0,
              "current": "", "out_folder": out_dir, "source": folder, "problems": [],
              "problems_more": 0, "elapsed": 0.0, "options": opts}
        with self._lock:
            self._st = st
        self._thread = threading.Thread(target=self._work, args=(found["pictures"], out_dir, opts, st, self._cancel),
                                        daemon=True)
        self._thread.start()
        return {"total": st["total"], "other": st["other"], "out_folder": out_dir}

    def _work(self, pictures, out_dir, opts, st, cancel):
        began = time.time()
        try:
            for src, rel in pictures:
                if cancel.is_set():
                    break
                with self._lock:
                    st["current"] = rel
                rec = convert_one(src, rel, out_dir, opts)
                with self._lock:
                    st["done"] += 1
                    st["elapsed"] = time.time() - began
                    if rec["ok"]:
                        st["ok"] += 1
                        st["bytes_in"] += rec["bytes_in"]
                        st["bytes_out"] += rec["bytes_out"]
                    else:
                        st["failed"] += 1
                        if len(st["problems"]) < MAX_PROBLEMS:
                            st["problems"].append({"name": rec["name"], "error": rec["error"]})
                        else:
                            st["problems_more"] += 1
            final = "cancelled" if cancel.is_set() else "done"
        except Exception as e:                    # should not happen; shown, not hidden
            final = "failed"
            with self._lock:
                st["message"] = _plain(e)
        with self._lock:
            st["state"] = final
            st["current"] = ""
            st["elapsed"] = time.time() - began

    def cancel(self):
        """Stop after the picture being written. Files already made stay (nothing is deleted)."""
        self._cancel.set()

    def wait(self, timeout=60):
        t = self._thread
        if t:
            t.join(timeout)

    def status(self):
        with self._lock:
            st = dict(self._st)
            st["problems"] = list(st.get("problems", []))
        if st.get("state") == "running" and st.get("total"):
            st["percent"] = int(100 * st["done"] / st["total"])
        return st
