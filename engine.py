"""BigMove engine: copy or move big files and folders. Works on Windows and Mac.

No window code here, so it can be tested on its own.
"""
import functools
import os
import queue
import shutil
import sys
import threading
import time
from collections import deque
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

CHUNK = 8 * 1024 * 1024          # 8 MB pieces, so progress moves even on one huge file
SMALL_FILE = 1024 * 1024         # files up to this size are copied a few at a time
SMALL_WORKERS = 4
READ_AHEAD = 4                   # pieces read ahead while earlier ones are being written


ALLOW_CLONE = True               # macOS: instant copies on the same APFS drive
NO_BUFFER_FROM = 1024 ** 3       # Windows: files this big skip the system cache (fixed drives only)


class Cancelled(Exception):
    pass


def _mac_native():
    """macOS copyfile(3): the system's own copier. Clones on the same APFS drive
    (instant), copies data, dates and attributes elsewhere, with progress and cancel."""
    import ctypes
    import ctypes.util
    import errno
    libc = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)
    ALL, UNLINK, CLONE, CLONE_FORCE = 0xF, 1 << 21, 1 << 24, 1 << 25
    STATUS_CB, COPIED = 6, 8
    COPY_DATA, PROGRESS, CONTINUE, QUIT = 4, 4, 0, 2
    CB = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_void_p,
                          ctypes.c_char_p, ctypes.c_char_p, ctypes.c_void_p)
    libc.copyfile_state_alloc.restype = ctypes.c_void_p
    libc.copyfile_state_free.argtypes = [ctypes.c_void_p]
    libc.copyfile_state_set.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p]
    libc.copyfile_state_get.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p]
    libc.copyfile.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_void_p, ctypes.c_uint32]
    libc.copyfile.restype = ctypes.c_int

    def copy(src, tmp, size, on_total, cancel_event, clone_only=False):
        if clone_only and not ALLOW_CLONE:
            raise OSError("clone not allowed")

        def _cb(what, stage, state, s, d, ctx):
            try:
                if what == COPY_DATA and stage == PROGRESS:
                    n = ctypes.c_int64(0)
                    libc.copyfile_state_get(state, COPIED, ctypes.byref(n))
                    on_total(n.value)
                    if cancel_event.is_set():
                        return QUIT
            except Exception:
                return QUIT
            return CONTINUE

        cb = CB(_cb)
        st = libc.copyfile_state_alloc()
        try:
            libc.copyfile_state_set(st, STATUS_CB, ctypes.cast(cb, ctypes.c_void_p))
            flags = ALL | UNLINK | (CLONE_FORCE if clone_only else CLONE if ALLOW_CLONE else 0)
            if libc.copyfile(os.fsencode(src), os.fsencode(tmp), st, flags) != 0:
                e = ctypes.get_errno()
                if e == errno.ECANCELED or cancel_event.is_set():
                    raise Cancelled
                raise OSError(e, os.strerror(e), src)
        finally:
            libc.copyfile_state_free(st)
        on_total(size)

    return copy


def _win_native():
    """Windows CopyFileExW: the system's own copier (several writes in flight at once),
    with progress and cancel. Very big files to a fixed drive skip the system cache."""
    import ctypes
    from ctypes import wintypes as wt
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    CONTINUE, CANCEL = 0, 1
    ALLOW_DECRYPTED, NO_BUFFERING, ABORTED, DRIVE_FIXED = 0x8, 0x1000, 1235, 3
    ROUTINE = ctypes.WINFUNCTYPE(wt.DWORD, ctypes.c_longlong, ctypes.c_longlong, ctypes.c_longlong,
                                 ctypes.c_longlong, wt.DWORD, wt.DWORD, wt.HANDLE, wt.HANDLE, wt.LPVOID)
    k32.CopyFileExW.argtypes = [wt.LPCWSTR, wt.LPCWSTR, ROUTINE, wt.LPVOID,
                                ctypes.POINTER(wt.BOOL), wt.DWORD]
    k32.CopyFileExW.restype = wt.BOOL
    k32.GetDriveTypeW.argtypes = [wt.LPCWSTR]
    k32.GetDriveTypeW.restype = wt.UINT

    def longpath(p):
        p = os.path.abspath(p)
        if p.startswith("\\\\?\\"):
            return p
        if p.startswith("\\\\"):
            return "\\\\?\\UNC\\" + p[2:]
        return "\\\\?\\" + p

    def copy(src, tmp, size, on_total, cancel_event, clone_only=False):
        def _cb(total, done, ssize, sdone, stream, reason, hs, hd, data):
            try:
                if cancel_event.is_set():
                    return CANCEL
                on_total(done)
                return CONTINUE
            except Exception:
                return CANCEL

        cb = ROUTINE(_cb)
        flags = ALLOW_DECRYPTED
        drive = os.path.splitdrive(os.path.abspath(tmp))[0]
        if size >= NO_BUFFER_FROM and len(drive) == 2 and k32.GetDriveTypeW(drive + "\\") == DRIVE_FIXED:
            flags |= NO_BUFFERING
        stop = wt.BOOL(False)
        if not k32.CopyFileExW(longpath(src), longpath(tmp), cb, None, ctypes.byref(stop), flags):
            err = ctypes.get_last_error()
            if err == ABORTED or cancel_event.is_set():
                raise Cancelled
            raise ctypes.WinError(err)
        on_total(size)

    return copy


def lp(path):
    """Windows: allow paths longer than 260 characters (deep folders). Elsewhere: unchanged."""
    if sys.platform != "win32" or not path:
        return path
    p = os.path.abspath(path)
    if p.startswith("\\\\?\\"):
        return p
    if p.startswith("\\\\"):
        return "\\\\?\\UNC\\" + p[2:]
    return "\\\\?\\" + p


def friendly(e):
    """Plain words for the usual reasons a single file fails."""
    import errno
    code = getattr(e, "errno", None)
    win = getattr(e, "winerror", None)
    if code in (errno.EACCES, errno.EPERM) or win in (5,):
        return "No permission to read or write it (it may be locked or protected)."
    if win in (32, 33):
        return "Another program has it open. Close that program and try again."
    if code == errno.ENOSPC or win in (39, 112):
        return "The destination drive is full."
    if code == errno.ENOENT or win in (2, 3):
        return "It disappeared while copying (it was moved or deleted)."
    if code == errno.ENAMETOOLONG or win in (206,):
        return "The name or folder path is too long for the destination."
    if code == errno.EINVAL or win in (123,):
        return "The name has characters the destination drive doesn't allow."
    if code == errno.EIO or win in (23, 1117):
        return "The drive reported a read/write error."
    return str(e) or e.__class__.__name__


RETRIES = 2                 # a failed file is tried again this many times (USB hiccups, brief locks)


def _load_native():
    try:
        if sys.platform == "darwin":
            return _mac_native()
        if sys.platform == "win32":
            return _win_native()
    except Exception:
        pass
    return None


NATIVE = _load_native()          # None means: use the plain Python copy loop


def _mac_disk(path):
    """What macOS knows about the drive that holds `path`."""
    top = mount_point(path)
    return _ask_diskutil(top, os.stat(top).st_dev)


@functools.lru_cache(maxsize=32)
def _ask_diskutil(top, device):
    """Asking takes a noticeable moment, so each drive is asked only once."""
    import plistlib
    import subprocess
    out = subprocess.run(["diskutil", "info", "-plist", top],
                         capture_output=True, timeout=10).stdout
    return plistlib.loads(out)


def is_solid_state(path):
    """True only when macOS says the drive has no spinning disk. A spinning or unknown
    drive gets one file at a time, because jumping between files slows it down."""
    try:
        return sys.platform == "darwin" and _mac_disk(path).get("SolidState") is True
    except Exception:
        return False


def is_fast_drive(path):
    """True for a built-in drive, where the system copier is the fastest method."""
    try:
        if sys.platform == "darwin":
            return bool(_mac_disk(path).get("Internal"))
        if sys.platform == "win32":
            import ctypes
            drive = os.path.splitdrive(os.path.abspath(path))[0]
            return len(drive) == 2 and ctypes.windll.kernel32.GetDriveTypeW(drive + "\\") == 3
    except Exception:
        pass
    return False
PART = ".bigmove-part"           # half-copied files carry this ending until finished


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


def scan(src, progress=None, cancel_event=None):
    """[(full_path, relative_path, size)], [relative dirs].

    Uses os.scandir: on Windows the size comes with the folder listing itself, so no
    extra disk request per file (much faster than os.walk + getsize on big folders).
    progress(files, bytes) is called a few times a second while counting."""
    if os.path.isfile(src):
        return [(src, "", os.path.getsize(src))], []
    files, dirs = [], []
    total = 0
    last = time.monotonic()
    stack = [(lp(src), "")]
    while stack:
        folder, rel_folder = stack.pop()
        try:
            it = os.scandir(folder)
        except OSError:
            continue
        with it:
            for entry in it:
                rel = os.path.join(rel_folder, entry.name) if rel_folder else entry.name
                try:
                    if entry.is_dir():
                        dirs.append(rel)
                        if not entry.is_symlink():   # like os.walk: don't follow folder links
                            stack.append((entry.path, rel))
                        continue
                    size = entry.stat().st_size
                except OSError:
                    size = 0
                files.append((entry.path, rel, size))
                total += size
        now = time.monotonic()
        if now - last > 0.15:
            last = now
            if cancel_event is not None and cancel_event.is_set():
                raise Cancelled
            if progress:
                progress(len(files), total)
    if progress:
        progress(len(files), total)
    return files, dirs


def list_files(src):
    return scan(src)


def check(src, dst_dir, progress=None, cancel_event=None, listing=None):
    """Look before starting. Returns facts for the window, or an 'error' text.
    The file list is kept under "_listing" so the copy can reuse it without counting again."""
    src, dst_dir = os.path.abspath(src), os.path.abspath(dst_dir)
    if not os.path.exists(src):
        return {"error": "The source can't be found."}
    if not os.path.isdir(dst_dir):
        return {"error": "The destination folder can't be found."}
    if os.path.isdir(src) and is_inside(dst_dir, src):
        return {"error": "The destination is inside the folder you are copying."}
    if os.path.realpath(os.path.dirname(src)) == os.path.realpath(dst_dir):
        return {"error": "It is already in that folder. Pick another destination."}
    if listing is None:
        listing = scan(src, progress, cancel_event)
    files = listing[0]
    target = os.path.join(dst_dir, os.path.basename(src.rstrip("\\/")))
    return {
        "files": len(files),
        "bytes": sum(f[2] for f in files),
        "is_folder": os.path.isdir(src),
        "exists": os.path.exists(target),
        "same_drive": same_drive(src, dst_dir),
        "free": shutil.disk_usage(dst_dir).free,
        "target": target,
        "_listing": listing,
    }


class Job:
    """One copy or move. Run it in a thread; read `snapshot()` for progress."""

    def __init__(self, src, dst_dir, mode="copy", clash="keep", listing=None):
        self.listing = listing               # file list already counted by the window, if any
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
        self.use_native = False
        self.clone_only = False
        self.native_files = 0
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
        def counting(n, b):
            with self.lock:
                self.total_files, self.total_bytes = n, b
        info = check(self.src, self.dst_dir, counting, self.cancel_flag, self.listing)
        if "error" in info:
            raise ValueError(info["error"])
        files, dirs = info["_listing"]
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
            os.makedirs(lp(target), exist_ok=True)
            for rel in dirs:
                try:
                    os.makedirs(lp(os.path.join(target, rel)), exist_ok=True)
                except OSError:
                    pass                         # its files will report the problem one by one

        quick = self.mode == "move" and info["same_drive"]
        # Pick the method for these drives (see is_fast_drive):
        #   both built-in      -> system copier + helper threads for small files
        #   both solid state   -> helper threads for small files (USB SSDs too)
        #   same drive, on Mac -> try an instant clone, else our own loop
        #   Windows            -> always the system copier (what Explorer uses)
        fast = is_fast_drive(self.src) and is_fast_drive(self.dst_dir)
        self.clone_only = not fast and sys.platform == "darwin" and info["same_drive"]
        self.use_native = NATIVE is not None and (fast or sys.platform == "win32" or self.clone_only)
        ssd = is_solid_state(self.src) and is_solid_state(self.dst_dir)
        workers = SMALL_WORKERS if fast or ssd else 1
        small_up_to = max(CHUNK, SMALL_FILE) if ssd else SMALL_FILE    # photo-sized files gain too on SSDs
        moved_ok = []

        def one(full, rel, size, d, skip, small):
            if self.cancel_flag.is_set():
                raise Cancelled
            with self.lock:
                self.current = rel or os.path.basename(full)
                self.current_size, self.current_done = (0 if small else size), 0
            if skip:
                self._tick(size)
                self._finish_file(rel, size, "skipped")
                return
            for attempt in range(RETRIES + 1):
                try:
                    os.makedirs(lp(os.path.dirname(d)), exist_ok=True)
                    if quick:
                        os.replace(lp(full), lp(d))    # same drive: rename, no data copied
                        self._tick(size)
                    else:
                        self._copy_one(full, d, size)
                        moved_ok.append((full, rel))
                    self._finish_file(rel, size, "moved" if self.mode == "move" else "copied")
                    return
                except Cancelled:
                    raise
                except Exception as e:
                    if attempt < RETRIES:
                        time.sleep(0.5 * (attempt + 1))
                        continue
                    # give up on this one file only; the rest carries on
                    with self.lock:
                        self.errors.append({"name": rel or os.path.basename(full), "error": friendly(e)})
                    self._finish_file(rel, size, "error")

        # Small files go to a few helper threads (the waiting is per file, not per byte);
        # big files are copied one at a time so they get the drive's full speed.
        with ThreadPoolExecutor(max_workers=workers) as pool:
            pending = set()
            try:
                for full, rel, size, d, skip in work:
                    if workers > 1 and size <= small_up_to and not quick:
                        pending.add(pool.submit(one, full, rel, size, d, skip, True))
                        if len(pending) >= workers * 16:
                            done, pending = wait(pending, return_when=FIRST_COMPLETED)
                            for f in done:
                                f.result()
                    else:
                        one(full, rel, size, d, skip, False)
                for f in pending:
                    f.result()
            except BaseException:
                self.cancel_flag.set()           # stop the helpers before leaving
                for f in pending:
                    f.cancel()
                raise

        if hasattr(os, "sync"):
            os.sync()                            # push everything out of memory onto the drive

        # Move to another drive: only delete originals once everything arrived
        # Each original is removed only after its own copy arrived and passed the size
        # check, so a file that failed simply stays where it was.
        if self.mode == "move":
            self.state = "cleaning"
            for full, rel in moved_ok:
                try:
                    os.remove(lp(full))
                except OSError as e:
                    with self.lock:
                        self.errors.append({"name": rel or os.path.basename(full),
                                            "error": "Copied, but the original could not be removed: " + friendly(e)})
            if is_folder:
                remove_empty_dirs(lp(self.src))
        if self.errors:
            self.state = "failed"
            n = len(self.errors)
            done = self.done_files - self.skipped - n
            files = lambda k: f"{k} file" + ("" if k == 1 else "s")
            if self.mode == "move":
                self.message = (f"{files(done)} moved. {files(n)} could not be moved and "
                                + ("is" if n == 1 else "are") + " still in the original place, untouched.")
            else:
                self.message = f"{files(done)} copied. {files(n)} could not be copied."

    def _copy_one(self, src, dst, size):
        src, dst = lp(src), lp(dst)
        tmp = dst + PART
        try:
            if os.path.lexists(tmp):
                os.remove(tmp)
            if not (self.use_native and self._copy_native(src, tmp, size)):
                self._copy_bytes(src, tmp, size)
                try:
                    shutil.copystat(src, tmp)
                except OSError:
                    pass                         # some drives can't store dates/permissions: keep the data
            got = os.path.getsize(tmp)
            if got != size:
                self._tick(-min(got, size))
                raise IOError("Size check failed after copying.")
            os.replace(tmp, dst)
        except BaseException:
            if os.path.lexists(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass
            raise

    def _copy_native(self, src, tmp, size):
        """The system's own copier. False means it could not do this file, so the
        plain loop takes over (and nothing counted so far is kept)."""
        seen = [0]

        def on_total(done):
            if done > seen[0]:
                self._tick(done - seen[0])
                seen[0] = done

        try:
            NATIVE(src, tmp, size, on_total, self.cancel_flag, self.clone_only)
            with self.lock:
                self.native_files += 1
            return True
        except Cancelled:
            raise
        except Exception:
            self._tick(-seen[0])
            if os.path.lexists(tmp):
                os.remove(tmp)
            if self.clone_only:
                self.use_native = False          # this drive can't clone: plain loop from now on
            return False

    def _copy_bytes(self, src, tmp, size):
        if size > CHUNK:
            return self._copy_ahead(src, tmp)
        buf = memoryview(bytearray(min(CHUNK, max(size, 65536))))   # one reusable buffer
        written = 0
        try:
            with open(src, "rb", buffering=0) as fi, open(tmp, "wb", buffering=0) as fo:
                while True:
                    if self.cancel_flag.is_set():
                        raise Cancelled
                    n = fi.readinto(buf)
                    if not n:
                        break
                    fo.write(buf[:n])
                    written += n
                    self._tick(n)
        except Exception:
            self._tick(-written)                 # this file will be tried again or reported
            raise

    def _copy_ahead(self, src, tmp):
        """Big files: a helper reads the next pieces while this thread writes, so the two
        drives work at the same time instead of taking turns."""
        empty, filled = queue.Queue(), queue.Queue()
        for _ in range(READ_AHEAD):
            empty.put(memoryview(bytearray(CHUNK)))
        written = 0

        def read(fi):
            try:
                while True:
                    buf = empty.get()
                    if buf is None:              # the writer has stopped
                        return
                    n = fi.readinto(buf)
                    filled.put((buf, n))
                    if not n:
                        return
            except BaseException as e:           # hand it to the writer, which reports it
                filled.put((None, e))

        try:
            with open(src, "rb", buffering=0) as fi, open(tmp, "wb", buffering=0) as fo:
                _skip_cache(fi)
                _skip_cache(fo)
                reader = threading.Thread(target=read, args=(fi,), daemon=True)
                reader.start()
                try:
                    while True:
                        buf, n = filled.get()
                        if buf is None:
                            raise n
                        if self.cancel_flag.is_set():
                            raise Cancelled
                        if not n:
                            break
                        fo.write(buf[:n])
                        written += n
                        self._tick(n)
                        empty.put(buf)
                finally:
                    empty.put(None)
                    reader.join()                # before the files are closed
        except Exception:
            self._tick(-written)                 # this file will be tried again or reported
            raise


def _skip_cache(f):
    """Mac: keep a big file out of the memory cache. Filling it makes long copies stall."""
    if sys.platform == "darwin":
        import fcntl
        try:
            fcntl.fcntl(f, fcntl.F_NOCACHE, 1)
        except OSError:
            pass                                 # only a speed hint: the copy works without it


def remove_empty_dirs(top):
    """Delete folders that are now empty, deepest first; keep any that still hold files."""
    for root, _, _ in sorted(os.walk(top), key=lambda w: -len(w[0])):
        try:
            os.rmdir(root)
        except OSError:
            pass
