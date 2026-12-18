"""BigMove engine: copy or move big files and folders. Works on Windows and Mac.

No window code here, so it can be tested on its own.
"""
import os
import shutil
import threading
import time
from collections import deque

CHUNK = 8 * 1024 * 1024          # 8 MB pieces, so progress moves even on one huge file
PART = ".bigmove-part"           # half-copied files carry this ending until finished


class Cancelled(Exception):
    pass


def mount_point(path):
    """The top folder of the drive that holds `path` (C:\\ on Windows, /Volumes/X on Mac)."""
    path = os.path.abspath(path)
    drive, _ = os.path.splitdrive(path)
    if drive:                                    # Windows
        return drive + os.sep
    dev = os.stat(path).st_dev
    while True:
        parent = os.path.dirname(path)
        if parent == path or os.stat(parent).st_dev != dev:
            return path
        path = parent


def drive_info(path):
    """Name, size and free space of the drive that holds `path`."""
    if not path or not os.path.exists(path):
        return None
    top = mount_point(path if os.path.isdir(path) else os.path.dirname(path) or path)
    usage = shutil.disk_usage(top)
    name = os.path.basename(top.rstrip("\\/")) or top.rstrip("\\/") or "Main drive"
    if top == "/":
        name = "Main drive"
    return {"name": name, "path": top, "total": usage.total, "free": usage.free,
            "used": usage.used}


def same_drive(a, b):
    try:
        return os.stat(a).st_dev == os.stat(b).st_dev
    except OSError:
        return False


def unique_name(path):
    """photo.jpg -> photo (2).jpg, Folder -> Folder (2)."""
    base, ext = os.path.splitext(path) if os.path.isfile(path) else (path, "")
    i = 2
    while os.path.exists(f"{base} ({i}){ext}"):
        i += 1
    return f"{base} ({i}){ext}"


def is_inside(child, parent):
    try:
        c, p = os.path.realpath(child), os.path.realpath(parent)
        return os.path.commonpath([c, p]) == p
    except ValueError:                           # different drives on Windows
        return False


def list_files(src):
    """[(full_path, relative_path, size)], [relative empty-or-not dirs]."""
    files, dirs = [], []
    if os.path.isfile(src):
        return [(src, "", os.path.getsize(src))], []
    for root, dnames, fnames in os.walk(src):
        rel_root = os.path.relpath(root, src)
        for d in dnames:
            dirs.append(os.path.normpath(os.path.join(rel_root, d)))
        for f in fnames:
            full = os.path.join(root, f)
            try:
                size = os.path.getsize(full)
            except OSError:
                size = 0
            files.append((full, os.path.normpath(os.path.join(rel_root, f)), size))
    return files, dirs


def check(src, dst_dir):
    """Look before starting. Returns facts for the window, or an 'error' text."""
    src, dst_dir = os.path.abspath(src), os.path.abspath(dst_dir)
    if not os.path.exists(src):
        return {"error": "The source can't be found."}
    if not os.path.isdir(dst_dir):
        return {"error": "The destination folder can't be found."}
    if os.path.isdir(src) and is_inside(dst_dir, src):
        return {"error": "The destination is inside the folder you are copying."}
    if os.path.realpath(os.path.dirname(src)) == os.path.realpath(dst_dir):
        return {"error": "It is already in that folder. Pick another destination."}
    files, _ = list_files(src)
    target = os.path.join(dst_dir, os.path.basename(src.rstrip("\\/")))
    return {
        "files": len(files),
        "bytes": sum(f[2] for f in files),
        "is_folder": os.path.isdir(src),
        "exists": os.path.exists(target),
        "same_drive": same_drive(src, dst_dir),
        "free": shutil.disk_usage(dst_dir).free,
        "target": target,
    }


class Job:
    """One copy or move. Run it in a thread; read `snapshot()` for progress."""

    def __init__(self, src, dst_dir, mode="copy", clash="keep"):
        self.src = os.path.abspath(src)
        self.dst_dir = os.path.abspath(dst_dir)
        self.mode = mode                         # "copy" or "move"
        self.clash = clash                       # "keep", "replace" or "skip"
        self.cancel_flag = threading.Event()
        self.lock = threading.Lock()
        self.state = "checking"                  # checking, running, cleaning, done, cancelled, failed
        self.message = ""
        self.total_bytes = self.done_bytes = 0
        self.total_files = self.done_files = self.skipped = 0
        self.current = ""
        self.current_size = self.current_done = 0
        self.recent = deque(maxlen=40)           # finished files, newest last
        self.errors = []
        self.samples = deque(maxlen=120)         # (time, bytes done) for the speed chart
        self.instant = False                     # True when a same-drive move was a rename
        self.started = self.ended = None

    # -- progress for the window ---------------------------------------
    def snapshot(self):
        with self.lock:
            now = time.time()
            speed = 0.0
            pts = [s for s in self.samples if now - s[0] <= 3]
            if len(pts) >= 2 and pts[-1][0] > pts[0][0]:
                speed = (pts[-1][1] - pts[0][1]) / (pts[-1][0] - pts[0][0])
            elapsed = ((self.ended or now) - self.started) if self.started else 0
            left = (self.total_bytes - self.done_bytes) / speed if speed > 0 else None
            return {
                "state": self.state, "message": self.message, "mode": self.mode,
                "instant": self.instant,
                "total_bytes": self.total_bytes, "done_bytes": self.done_bytes,
                "total_files": self.total_files, "done_files": self.done_files,
                "skipped": self.skipped,
                "current": self.current, "current_size": self.current_size,
                "current_done": self.current_done,
                "speed": speed, "elapsed": elapsed, "left": left,
                "recent": list(self.recent)[-12:],
                "errors": self.errors[-50:], "error_count": len(self.errors),
            }

    def cancel(self):
        self.cancel_flag.set()

    def _tick(self, n):
        with self.lock:
            self.done_bytes += n
            self.current_done += n
            now = time.time()
            if not self.samples or now - self.samples[-1][0] > 0.1:
                self.samples.append((now, self.done_bytes))

    def _finish_file(self, rel, size, status):
        with self.lock:
            self.done_files += 1
            if status == "skipped":
                self.skipped += 1
            self.recent.append({"name": rel or os.path.basename(self.src),
                                "size": size, "status": status})

    # -- the work --------------------------------------------------------
    def run(self):
        self.started = time.time()
        try:
            self._run()
            if self.state not in ("failed",):
                self.state = "done"
        except Cancelled:
            self.state = "cancelled"
            self.message = "Nothing half-copied was left behind, and the originals are untouched."
        except Exception as e:                   # anything unexpected: report, keep originals
            self.state = "failed"
            self.message = str(e)
        finally:
            self.ended = time.time()
            with self.lock:
                self.samples.append((self.ended, self.done_bytes))

    def _run(self):
        info = check(self.src, self.dst_dir)
        if "error" in info:
            raise ValueError(info["error"])
        files, dirs = list_files(self.src)
        target = info["target"]
        if info["exists"] and self.clash == "keep":
            target = unique_name(target)
        is_folder = info["is_folder"]

        def dest_of(rel):
            return os.path.join(target, rel) if is_folder else target

        # Plan: which files will really be written
        work = []
        for full, rel, size in files:
            d = dest_of(rel)
            skip = os.path.exists(d) and self.clash == "skip"
            work.append((full, rel, size, d, skip))
        with self.lock:
            self.total_files = len(work)
            self.total_bytes = sum(w[2] for w in work)

        # Same-drive move into a free name: one instant rename
        if self.mode == "move" and info["same_drive"] and not os.path.exists(target):
            os.rename(self.src, target)
            self.instant = True
            with self.lock:
                self.done_bytes = self.total_bytes
                self.done_files = self.total_files
                self.recent.append({"name": os.path.basename(target),
                                    "size": self.total_bytes, "status": "moved"})
                self.samples.append((time.time(), self.done_bytes))
            self.message = "Moved instantly (same drive)."
            return

        need = sum(w[2] for w in work if not w[4])
        if not info["same_drive"] and need > shutil.disk_usage(self.dst_dir).free:
            raise ValueError("Not enough free space on the destination drive.")

        self.state = "running"
        if is_folder:
            os.makedirs(target, exist_ok=True)
            for rel in dirs:
                os.makedirs(os.path.join(target, rel), exist_ok=True)

        quick = self.mode == "move" and info["same_drive"]
        moved_ok = []
        for full, rel, size, d, skip in work:
            if self.cancel_flag.is_set():
                raise Cancelled
            with self.lock:
                self.current, self.current_size, self.current_done = rel or os.path.basename(full), size, 0
            if skip:
                self._tick(size)
                self._finish_file(rel, size, "skipped")
                continue
            try:
                os.makedirs(os.path.dirname(d), exist_ok=True)
                if quick:
                    os.replace(full, d)          # same drive: rename, no data copied
                    self._tick(size)
                else:
                    self._copy_one(full, d, size)
                    moved_ok.append(full)
                self._finish_file(rel, size, "moved" if self.mode == "move" else "copied")
            except Cancelled:
                raise
            except Exception as e:
                with self.lock:
                    self.errors.append({"name": rel or os.path.basename(full), "error": str(e)})
                self._finish_file(rel, size, "error")

        # Move to another drive: only delete originals once everything arrived
        if self.mode == "move":
            if self.errors:
                self.state = "failed"
                self.message = (f"{len(self.errors)} file(s) failed, so the originals "
                                "were kept. The copies that worked are in the destination.")
                return
            self.state = "cleaning"
            for full in moved_ok:
                os.remove(full)
            if is_folder:
                remove_empty_dirs(self.src)
        if self.errors:
            self.state = "failed"
            self.message = f"{len(self.errors)} file(s) could not be copied."

    def _copy_one(self, src, dst, size):
        tmp = dst + PART
        try:
            with open(src, "rb") as fi, open(tmp, "wb") as fo:
                while True:
                    if self.cancel_flag.is_set():
                        raise Cancelled
                    buf = fi.read(CHUNK)
                    if not buf:
                        break
                    fo.write(buf)
                    self._tick(len(buf))
            shutil.copystat(src, tmp)
            if os.path.getsize(tmp) != size:
                raise IOError("Size check failed after copying.")
            os.replace(tmp, dst)
        except BaseException:
            if os.path.exists(tmp):
                os.remove(tmp)
            raise


def remove_empty_dirs(top):
    """Delete folders that are now empty, deepest first; keep any that still hold files."""
    for root, _, _ in sorted(os.walk(top), key=lambda w: -len(w[0])):
        try:
            os.rmdir(root)
        except OSError:
            pass
