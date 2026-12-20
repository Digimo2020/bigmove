"""BigMove engine: copy or move big files and folders. Works on Windows and Mac.

No window code here, so it can be tested on its own.
"""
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
    if win in (32, 33):              # checked first: Windows also labels these "access denied"
        return "Another program has it open. Close that program and try again."
    if code in (errno.EACCES, errno.EPERM) or win in (5,):
        return "No permission to read or write it (it may be locked or protected)."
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


def is_fast_drive(path):
    """True for a built-in drive. Measured: the system copier and helper threads are
    faster there, but slower on USB drives, where the plain loop wins."""
    try:
        if sys.platform == "darwin":
            import plistlib
            import subprocess
            out = subprocess.run(["diskutil", "info", "-plist", mount_point(path)],
                                 capture_output=True, timeout=10).stdout
            return bool(plistlib.loads(out).get("Internal"))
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


def walk(src, cancel_event=None):
    """Yield ("dir", rel) and ("file", full_path, rel, size) as they are found, one
    folder at a time, so copying can start before counting has finished.

    Uses os.scandir: on Windows the size comes with the folder listing itself, so no
    extra disk request per file (much faster than os.walk + getsize on big folders).
    Yields ("tick",) after each folder, so a caller can report progress or stop."""
    if os.path.isfile(src):
        yield ("file", src, "", os.path.getsize(src))
        return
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
                        yield ("dir", rel)
                        if not entry.is_symlink():   # like os.walk: don't follow folder links
                            stack.append((entry.path, rel))
                        continue
                    size = entry.stat().st_size
                except OSError:
                    size = 0
                yield ("file", entry.path, rel, size)
        if cancel_event is not None and cancel_event.is_set():
            raise Cancelled
        yield ("tick",)


SCAN_THREADS = 4   # folders listed at the same time. Measured on an NVMe drive, cold:
                   # one at a time took 2.4x as long as when cached; 8 at once only ~1.1x.
                   # When cached, more threads only add overhead, so 4 is the middle.


def fast_walk(src, cancel_event=None, threads=SCAN_THREADS):
    """Like walk(), but lists several folders at the same time.

    Most of counting is waiting for the drive to answer "what is in this folder?".
    Asking about several folders at once keeps an SSD busy, and the system lists
    folders with the Python lock released, so threads really overlap. A folder's
    ("dir", rel) still comes before anything inside it."""
    if threads <= 1 or os.path.isfile(src):
        yield from walk(src, cancel_event)
        return
    out = queue.Queue()
    work = queue.Queue()
    stop = threading.Event()
    lock = threading.Lock()
    pending = [1]
    DONE = object()

    def lister():
        while not stop.is_set():
            job = work.get()
            if job is None:
                return
            folder, rel_folder = job
            batch, subs = [], []
            try:
                with os.scandir(folder) as it:
                    for entry in it:
                        rel = os.path.join(rel_folder, entry.name) if rel_folder else entry.name
                        try:
                            if entry.is_dir():
                                batch.append(("dir", rel))
                                if not entry.is_symlink():
                                    subs.append((entry.path, rel))
                                continue
                            size = entry.stat().st_size
                        except OSError:
                            size = 0
                        batch.append(("file", entry.path, rel, size))
            except OSError:
                pass                             # unreadable folder: skipped, like walk()
            out.put(batch)                       # this folder first, then its sub-folders
            with lock:
                pending[0] += len(subs) - 1
                finished = pending[0] == 0
            for s in subs:
                work.put(s)
            if finished:
                out.put(DONE)

    work.put((lp(src), ""))
    pool = [threading.Thread(target=lister, daemon=True) for _ in range(threads)]
    for t in pool:
        t.start()
    try:
        while True:
            try:
                batch = out.get(timeout=0.25)
            except queue.Empty:
                if cancel_event is not None and cancel_event.is_set():
                    raise Cancelled
                continue
            if batch is DONE:
                return
            yield from batch
            if cancel_event is not None and cancel_event.is_set():
                raise Cancelled
            yield ("tick",)
    finally:
        stop.set()
        for _ in pool:
            work.put(None)


class Scanner:
    """Counts a folder in the background and keeps what it found.

    The window starts one as soon as both sides are chosen. When Start is pressed
    the copy follows the same Scanner, so nothing is counted twice: files found so
    far are sent at once, and new ones as they are found."""

    def __init__(self, src, threads=None):
        self.src = os.path.abspath(src)
        self.items = []                          # ("dir", rel) and ("file", full, rel, size)
        self.files = self.bytes = 0
        self.done = False
        self.error = None
        self.cancel = threading.Event()
        self._cond = threading.Condition()
        self._threads = threads
        self.started = time.time()
        self.took = None
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        threads = self._threads
        if threads is None:                      # spinning disks and USB sticks: fewer at once
            threads = 2 if drive_kind(self.src) in ("hdd", "removable") else SCAN_THREADS
        batch = []
        try:
            for item in fast_walk(self.src, self.cancel, threads):
                if item[0] == "tick":
                    if batch:
                        self._add(batch)
                        batch = []
                    continue
                batch.append(item)
                if len(batch) >= 2000:
                    self._add(batch)
                    batch = []
            self._add(batch)
        except BaseException as e:               # cancelled, or an unreadable source
            self.error = e
        finally:
            with self._cond:
                self.done = True
                self.took = time.time() - self.started
                self._cond.notify_all()

    def _add(self, batch):
        if not batch:
            return
        n = b = 0
        for it in batch:
            if it[0] == "file":
                n += 1
                b += it[3]
        with self._cond:
            self.items.extend(batch)
            self.files += n
            self.bytes += b
            self._cond.notify_all()

    def follow(self, cancel_event=None):
        """Every item, in order: what was found so far at once, then new ones as they come."""
        i = 0
        while True:
            with self._cond:
                while i >= len(self.items) and not self.done:
                    self._cond.wait(0.25)
                    if cancel_event is not None and cancel_event.is_set():
                        raise Cancelled
                chunk = self.items[i:]
                finished = self.done
            i += len(chunk)
            yield from chunk
            if finished and i >= len(self.items):
                if self.error is not None and not isinstance(self.error, Cancelled):
                    raise self.error
                if isinstance(self.error, Cancelled):
                    raise Cancelled
                return

    def listing(self):
        """(files, dirs) like scan(), once done."""
        files = [it[1:] for it in self.items if it[0] == "file"]
        dirs = [it[1] for it in self.items if it[0] == "dir"]
        return files, dirs


def scan(src, progress=None, cancel_event=None):
    """[(full_path, relative_path, size)], [relative dirs].
    progress(files, bytes) is called a few times a second while counting."""
    files, dirs = [], []
    total = 0
    last = time.monotonic()
    for item in fast_walk(src, cancel_event):
        if item[0] == "file":
            files.append(item[1:])
            total += item[3]
        elif item[0] == "dir":
            dirs.append(item[1])
        else:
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


# -- drive health and drive type (for safety and for turbo) ------------------

def drive_works(folder):
    """True if a small test file can really be written to this drive.

    os.fsync forces it past Windows' memory cache onto the disk itself. A drive
    that has dropped off the computer can still look fine in Explorer and accept
    writes into memory; this is where it fails ("Delayed Write Failed")."""
    probe = os.path.join(folder, ".bigmove-drive-check-%d.tmp" % os.getpid())
    try:
        fd = os.open(lp(probe), os.O_CREAT | os.O_WRONLY | os.O_TRUNC | getattr(os, "O_BINARY", 0))
        try:
            os.write(fd, os.urandom(4096))
            os.fsync(fd)
        finally:
            os.close(fd)
        return True
    except OSError:
        return False
    finally:
        try:
            os.remove(lp(probe))
        except OSError:
            pass


def drive_kind(path, timeout=3.0):
    """'ssd', 'hdd' (spinning disk), 'removable' (USB stick, SD card) or 'unknown'.
    Decides how many files are copied at the same time: several at once is much
    faster on SSDs and much slower on spinning disks, whose head has to jump.

    Asked on a helper thread: a busy USB drive can take minutes to answer, and
    then the answer is simply 'unknown' after a few seconds."""
    out = ["unknown"]
    t = threading.Thread(target=lambda: out.__setitem__(0, _drive_kind(path)), daemon=True)
    t.start()
    t.join(timeout)
    return out[0]


def _drive_kind(path):
    try:
        if sys.platform == "win32":
            return _win_drive_kind(path)
        if sys.platform == "darwin":
            import plistlib
            import subprocess
            out = subprocess.run(["diskutil", "info", "-plist", mount_point(path)],
                                 capture_output=True, timeout=10).stdout
            info = plistlib.loads(out)
            if info.get("Ejectable") and not info.get("SolidState"):
                return "removable"
            return "ssd" if info.get("SolidState") else "hdd"
    except Exception:
        pass
    return "unknown"


def _win_drive_kind(path):
    import ctypes
    from ctypes import wintypes as wt
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    drive = os.path.splitdrive(os.path.abspath(path))[0]
    if len(drive) != 2:
        return "unknown"                         # network share
    kind = k32.GetDriveTypeW(drive + "\\")
    if kind == 2:                                # DRIVE_REMOVABLE
        return "removable"
    if kind != 3:                                # not DRIVE_FIXED
        return "unknown"

    class Query(ctypes.Structure):               # STORAGE_PROPERTY_QUERY
        _fields_ = [("PropertyId", wt.DWORD), ("QueryType", wt.DWORD), ("Extra", ctypes.c_ubyte * 1)]

    class SeekPenalty(ctypes.Structure):         # DEVICE_SEEK_PENALTY_DESCRIPTOR
        _fields_ = [("Version", wt.DWORD), ("Size", wt.DWORD), ("IncursSeekPenalty", ctypes.c_ubyte)]

    k32.CreateFileW.restype = wt.HANDLE
    k32.CreateFileW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, wt.LPVOID, wt.DWORD, wt.DWORD, wt.HANDLE]
    k32.DeviceIoControl.argtypes = [wt.HANDLE, wt.DWORD, wt.LPVOID, wt.DWORD, wt.LPVOID, wt.DWORD,
                                    ctypes.POINTER(wt.DWORD), wt.LPVOID]
    h = k32.CreateFileW("\\\\.\\" + drive, 0, 3, None, 3, 0, None)   # no access needed for this query
    if not h or h == wt.HANDLE(-1).value:
        return "unknown"
    try:
        q, out, got = Query(7, 0), SeekPenalty(), wt.DWORD(0)       # 7 = StorageDeviceSeekPenaltyProperty
        ok = k32.DeviceIoControl(h, 0x2D1400, ctypes.byref(q), ctypes.sizeof(q),   # IOCTL_STORAGE_QUERY_PROPERTY
                                 ctypes.byref(out), ctypes.sizeof(out), ctypes.byref(got), None)
        if not ok or got.value < ctypes.sizeof(out):
            return "unknown"
        return "hdd" if out.IncursSeekPenalty else "ssd"
    finally:
        k32.CloseHandle(h)


# Small files at the same time when both drives are SSDs. Measured on an NVMe SSD with
# 3,000 small files and one 400 MB file: 1 at a time 3.97 s, 4 at a time 1.67 s,
# 8 at a time 1.76 s. So more than 4 brings nothing; 4 it is.
TURBO_WORKERS = 4


def plan_speed(src, dst, fast):
    """How many small files to copy at once, and a short note for the window."""
    if not fast:
        return 1, "One file at a time (best for USB and external drives)"
    kinds = {drive_kind(src), drive_kind(dst)}
    if "hdd" in kinds:
        return 1, "One file at a time (best for a spinning hard drive)"
    if "removable" in kinds:
        return 1, "One file at a time (best for USB sticks and cards)"
    if kinds == {"ssd"}:
        return TURBO_WORKERS, f"Turbo: {TURBO_WORKERS} small files at a time (SSD to SSD)"
    return SMALL_WORKERS, f"{SMALL_WORKERS} small files at a time"


def list_files(src):
    return scan(src)


def precheck(src, dst_dir):
    """The quick checks that need no counting. An error text, or None."""
    src, dst_dir = os.path.abspath(src), os.path.abspath(dst_dir)
    if not os.path.exists(src):
        return "The source can't be found."
    if not os.path.isdir(dst_dir):
        return "The destination folder can't be found."
    if os.path.isdir(src) and is_inside(dst_dir, src):
        return "The destination is inside the folder you are copying."
    if os.path.realpath(os.path.dirname(src)) == os.path.realpath(dst_dir):
        return "It is already in that folder. Pick another destination."
    return None


def broken_drive_text(folder):
    drive = drive_info(folder)
    name = (drive or {}).get("name") or folder
    return (f"The destination drive ({name}) is not working: Windows could not save a test file to it. "
            "It may have been unplugged or be failing. Nothing more is copied there. "
            "Restart the computer or plug the drive in again, or pick another drive.")


def check(src, dst_dir, progress=None, cancel_event=None, listing=None):
    """Look before starting. Returns facts for the window, or an 'error' text.
    The file list is kept under "_listing" so the copy can reuse it without counting again."""
    src, dst_dir = os.path.abspath(src), os.path.abspath(dst_dir)
    err = precheck(src, dst_dir)
    if err:
        return {"error": err}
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

    def __init__(self, src, dst_dir, mode="copy", clash="keep", listing=None, ask=False,
                 scanner=None):
        self.listing = listing               # file list already counted by the window, if any
        self.scanner = scanner               # or the window's count, still running or finished
        # ask=True: a file that still fails after its retries is put on hold and the
        # person is asked (try again / skip) while the other files keep going.
        # ask=False: it is skipped and reported at the end.
        self.ask = ask
        self.questions = []                      # files on hold, waiting for an answer
        self._qid = 0
        self._answered = threading.Event()
        self.held_bytes = 0                      # bytes of files on hold (not in the time estimate)
        self.copy_started = None                 # when data really started moving
        self.counting = False                    # True while files are still being found
        self.speed_note = ""                     # how it copies, in words (turbo or one at a time)
        self.workers = 1
        self._drive_lock = threading.Lock()
        self._drive_ok = threading.Event()       # cleared while the destination drive is down
        self._drive_ok.set()
        self._drive_question = None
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
    @staticmethod
    def _rate(pts):
        if len(pts) >= 2 and pts[-1][0] > pts[0][0]:
            return (pts[-1][1] - pts[0][1]) / (pts[-1][0] - pts[0][0])
        return 0.0

    def estimate(self, now=None):
        """Seconds left, or None only before any data has moved.

        Uses the speed of the last 10 seconds (steadier than the 3-second speed shown
        on screen), and falls back to the average since copying began, so a pause on
        one slow file still gives a number. Files on hold are left out."""
        now = now or time.time()
        if self.state == "done":
            return 0.0
        remaining = max(0, self.total_bytes - self.done_bytes - self.held_bytes)
        if remaining == 0 and self.state in ("running", "waiting", "cleaning"):
            return 0.0
        pts = [s for s in self.samples if now - s[0] <= 10]
        rate = self._rate(pts) if len(pts) >= 2 and pts[-1][0] - pts[0][0] >= 1 else 0.0
        if rate <= 0 and self.copy_started and self.done_bytes > 0:
            rate = self.done_bytes / max(0.001, now - self.copy_started)
        return remaining / rate if rate > 0 else None

    def _sync_totals(self):
        """While counting, the totals are what the count has found so far."""
        sc = self.scanner
        if sc is not None and self.listing is None:
            with self.lock:
                self.total_files, self.total_bytes = sc.files, sc.bytes

    def snapshot(self):
        if self.counting:
            self._sync_totals()
        with self.lock:
            now = time.time()
            speed = self._rate([s for s in self.samples if now - s[0] <= 3])
            elapsed = ((self.ended or now) - self.started) if self.started else 0
            left = self.estimate(now)
            return {
                "questions": [{"id": q["id"], "name": q["name"], "reason": q["reason"],
                               "kind": q["kind"], "answer": q.get("answer")}
                              for q in self.questions],
                "held_bytes": self.held_bytes,
                "counting": self.counting,
                "speed_note": self.speed_note,
                "workers": self.workers,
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
        self._answered.set()                     # wake a job that is waiting for answers
        self._drive_ok.set()                     # and threads waiting for the drive

    # -- the destination drive stops working --------------------------------
    def _drive_gate(self):
        """Called by a copying thread after a file failed. If the destination drive
        itself is down, pause the whole job behind ONE question (not one per file)
        and return when it works again, so the caller tries its file once more.
        Returns False when the drive is fine (the file itself is the problem)."""
        if drive_works(self.dst_dir):
            return False
        if not self.ask:
            raise ValueError(broken_drive_text(self.dst_dir))
        with self._drive_lock:
            if self._drive_ok.is_set():          # first thread to notice: ask once
                self._drive_ok.clear()
                with self.lock:
                    self._qid += 1
                    self._drive_question = {"id": self._qid, "name": drive_info(self.dst_dir)["name"]
                                            if drive_info(self.dst_dir) else self.dst_dir,
                                            "reason": broken_drive_text(self.dst_dir), "size": 0,
                                            "kind": "drive", "_retry": None, "_skip": None}
                    self.questions.insert(0, self._drive_question)
        while not self._drive_ok.wait(0.25):
            pass
        if self.cancel_flag.is_set():
            raise Cancelled
        return True

    def _answer_drive(self, q, choice):
        """Answered straight away (copying threads are paused, so nobody else would)."""
        if choice == "skip":                     # "Stop": end the job, keep what arrived
            self.cancel()
            return True
        if drive_works(self.dst_dir):
            with self.lock:
                self.questions = [x for x in self.questions if x is not q]
                self._drive_question = None
            self._drive_ok.set()
        else:
            q["reason"] = broken_drive_text(self.dst_dir) + " (Checked again just now: still not working.)"
        return True

    # -- files on hold: ask the person, keep the rest going -----------------
    def answer(self, qid, choice):
        """The person's answer for one file on hold: "retry" or "skip"."""
        if choice not in ("retry", "skip"):
            return False
        with self.lock:
            q = self._drive_question
        if q is not None and q["id"] == qid:
            return self._answer_drive(q, choice)
        with self.lock:
            for q in self.questions:
                if q["id"] == qid and not q.get("answer") and q["kind"] != "drive":
                    q["answer"] = choice
                    self._answered.set()
                    return True
        return False

    def answer_all(self, choice):
        with self.lock:
            ids = [q["id"] for q in self.questions if not q.get("answer") and q["kind"] != "drive"]
        return sum(self.answer(i, choice) for i in ids)

    def _hold(self, name, reason, size, kind, retry, skip):
        with self.lock:
            self._qid += 1
            self.questions.append({"id": self._qid, "name": name, "reason": reason, "size": size,
                                   "kind": kind, "_retry": retry, "_skip": skip})
            self.held_bytes += size

    def _handle_answers(self):
        """Do what the person chose for each answered file (on the job's own thread)."""
        self._answered.clear()                   # before taking answers, so none is missed
        with self.lock:
            ready = [q for q in self.questions if q.get("answer") and q["kind"] != "drive"]
            self.questions = [q for q in self.questions if q not in ready]
            for q in ready:
                self.held_bytes -= q["size"]
        for q in ready:
            if self.cancel_flag.is_set():
                raise Cancelled
            (q["_retry"] if q["answer"] == "retry" else q["_skip"])()

    def _wait_for_answers(self):
        """Everything else is finished: wait until every file on hold has an answer."""
        before = self.state
        while True:
            self._handle_answers()
            with self.lock:
                waiting = bool(self.questions)
            if not waiting:
                break
            self.state = "waiting"
            self._answered.wait(0.25)
            if self.cancel_flag.is_set():
                raise Cancelled
        self.state = before

    def _error(self, name, text):
        with self.lock:
            self.errors.append({"name": name, "error": text})

    def _tick(self, n):
        with self.lock:
            if self.copy_started is None and n > 0:
                self.copy_started = time.time()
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
        err = precheck(self.src, self.dst_dir)
        if err:
            raise ValueError(err)
        # Is the destination drive really there? (A drive that dropped off the
        # computer can still show in Explorer and swallow writes into memory.)
        if not drive_works(self.dst_dir):
            raise ValueError(broken_drive_text(self.dst_dir))

        is_folder = os.path.isdir(self.src)
        target = os.path.join(self.dst_dir, os.path.basename(self.src.rstrip("\\/")))
        if os.path.exists(target) and self.clash == "keep":
            target = unique_name(target)
        same = same_drive(self.src, self.dst_dir)

        def dest_of(rel):
            return os.path.join(target, rel) if is_folder else target

        sc = self.scanner
        if self.listing is None and sc is not None and sc.done and sc.error is None:
            self.listing = sc.listing()          # the window finished counting: use its list
        if self.listing is not None:             # the window already counted: use its list
            files, _dirs = self.listing
            with self.lock:
                self.total_files = len(files)
                self.total_bytes = sum(f[2] for f in files)

        # Same-drive move into a free name: one instant rename, no counting needed
        if self.mode == "move" and same and not os.path.exists(target):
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

        free_at_start = shutil.disk_usage(self.dst_dir).free
        if self.listing is not None and not same:
            need = sum(f[2] for f in self.listing[0]
                       if not (self.clash == "skip" and os.path.exists(dest_of(f[1]))))
            if need > free_at_start:
                raise ValueError("Not enough free space on the destination drive.")

        self.state = "running"
        if is_folder:
            os.makedirs(lp(target), exist_ok=True)

        quick = self.mode == "move" and same
        # Pick the method for these drives (see is_fast_drive and plan_speed):
        #   both built-in      -> system copier; small files several at a time on SSDs
        #   spinning disk/USB  -> one file at a time (the head would jump between files)
        #   same drive, on Mac -> try an instant clone, else the plain loop
        #   Windows            -> always the system copier (what Explorer uses)
        fast = is_fast_drive(self.src) and is_fast_drive(self.dst_dir)
        self.workers, self.speed_note = plan_speed(self.src, self.dst_dir, fast)
        if quick:
            self.speed_note = "Same drive: each file is renamed, nothing is copied"
        self.clone_only = not fast and sys.platform == "darwin" and same
        self.use_native = NATIVE is not None and (fast or sys.platform == "win32" or self.clone_only)
        workers = self.workers
        moved_ok = []
        planned = [0]                            # bytes this job will write (free space check)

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
            while True:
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
                        failure = e
                # Is it this file, or is the whole destination drive gone? A dead drive
                # pauses everything behind one question, then this file is tried again.
                if not self._drive_gate():
                    break
            name, reason = rel or os.path.basename(full), friendly(failure)
            if self.ask:
                # put this one file on hold and ask; the rest carries on meanwhile
                def skip_it():
                    self._error(name, "You chose to skip it. " + reason)
                    self._finish_file(rel, size, "error")
                self._hold(name, reason, size, "copy",
                           lambda: one(full, rel, size, d, False, False), skip_it)
                return
            # give up on this one file only; the rest carries on
            self._error(name, reason)
            self._finish_file(rel, size, "error")

        # Where the files come from: the window's list, or found while copying.
        found = queue.Queue(maxsize=50_000)
        END = object()

        def finder():
            """Counts in the background and hands each file over at once, so copying
            starts straight away instead of after the whole folder was counted."""
            # Follow the window's count if it is still running (nothing is counted
            # twice), else start one. Totals come from the count, not from the queue.
            sc = self.scanner if self.scanner is not None and self.scanner.src == self.src else None
            if sc is None:
                sc = self.scanner = Scanner(self.src)
            try:
                for item in sc.follow(self.cancel_flag):
                    if item[0] != "tick":
                        found.put(item)
            except BaseException as e:           # cancelled, or an unreadable source
                found.put(("error", e))
            finally:
                self._sync_totals()
                self.counting = False
                found.put(END)

        def items():
            if self.listing is not None:
                files, dirs = self.listing
                for rel in dirs:
                    yield ("dir", rel)
                for f in files:
                    yield ("file",) + tuple(f)
                return
            self.counting = True
            threading.Thread(target=finder, daemon=True).start()
            while True:
                try:
                    item = found.get(timeout=0.25)
                except queue.Empty:
                    if self.cancel_flag.is_set():
                        raise Cancelled
                    continue
                if item is END:
                    return
                if item[0] == "error":
                    if isinstance(item[1], Cancelled):
                        raise Cancelled
                    raise item[1]
                yield item

        # Small files go to a few helper threads (the waiting is per file, not per byte);
        # big files are copied one at a time so they get the drive's full speed.
        with ThreadPoolExecutor(max_workers=workers) as pool:
            pending = set()
            try:
                for item in items():
                    if self._answered.is_set():
                        self._handle_answers()   # an answer came in: act on it between files
                    if item[0] == "dir":
                        try:
                            os.makedirs(lp(os.path.join(target, item[1])), exist_ok=True)
                        except OSError:
                            pass                 # its files will report the problem one by one
                        continue
                    _, full, rel, size = item
                    d = dest_of(rel)
                    skip = self.clash == "skip" and os.path.exists(d)
                    if not skip and not same:
                        planned[0] += size
                        if self.listing is None and planned[0] > free_at_start:
                            raise ValueError("Not enough free space on the destination drive. The files "
                                             "that arrived are kept, and nothing was removed from the source.")
                    if workers > 1 and size <= SMALL_FILE and not quick:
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
                self._drive_ok.set()
                for f in pending:
                    f.cancel()
                raise

        self._wait_for_answers()                 # files on hold: wait until each one is decided

        if hasattr(os, "sync"):
            os.sync()                            # push everything out of memory onto the drive

        # Move to another drive: each original is removed only after its own copy
        # arrived, passed the size check and was forced onto the disk. And not at all
        # if the destination drive stopped working in the meantime.
        if self.mode == "move":
            self.state = "cleaning"
            if moved_ok and not drive_works(self.dst_dir):
                raise ValueError(broken_drive_text(self.dst_dir) + " No originals were removed.")
            for full, rel in moved_ok:
                self._remove_original(full, rel)
            self._wait_for_answers()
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

    def _remove_original(self, full, rel):
        """Move to another drive: delete one original whose copy has arrived."""
        try:
            os.remove(lp(full))
        except OSError as e:
            name, reason = rel or os.path.basename(full), friendly(e)
            if self.ask:
                self._hold(name, "It was copied, but the original could not be removed. " + reason, 0, "remove",
                           lambda: self._remove_original(full, rel),
                           lambda: self._error(name, "Copied. You chose to leave the original in place."))
            else:
                self._error(name, "Copied, but the original could not be removed: " + reason)

    def _copy_one(self, src, dst, size):
        src, dst = lp(src), lp(dst)
        tmp = dst + PART
        try:
            if os.path.lexists(tmp):
                os.remove(tmp)
            native_error = self._copy_native(src, tmp, size) if self.use_native else False
            if native_error is not None:
                try:
                    self._copy_bytes(src, tmp, size)
                except OSError as e:
                    # Keep the system copier's reason when it is the clearer one: the
                    # plain loop only says "access denied" for a file another program has open.
                    if getattr(native_error, "winerror", None) in (32, 33):
                        raise native_error from e
                    raise
                try:
                    shutil.copystat(src, tmp)
                except OSError:
                    pass                         # some drives can't store dates/permissions: keep the data
            got = os.path.getsize(tmp)
            if got != size:
                self._tick(-min(got, size))
                raise IOError("Size check failed after copying.")
            if self.mode == "move":
                # The original will be deleted: make sure the copy is on the disk
                # itself, not only in Windows' memory cache.
                with open(tmp, "rb+") as fh:
                    os.fsync(fh.fileno())
            os.replace(tmp, dst)
        except BaseException:
            if os.path.lexists(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass
            raise

    def _copy_native(self, src, tmp, size):
        """The system's own copier. Returns None when it copied the file; otherwise the
        error, and the plain loop takes over (nothing counted so far is kept)."""
        seen = [0]

        def on_total(done):
            if done > seen[0]:
                self._tick(done - seen[0])
                seen[0] = done

        try:
            NATIVE(src, tmp, size, on_total, self.cancel_flag, self.clone_only)
            with self.lock:
                self.native_files += 1
            return None
        except Cancelled:
            raise
        except Exception as e:
            self._tick(-seen[0])
            if os.path.lexists(tmp):
                os.remove(tmp)
            if self.clone_only:
                self.use_native = False          # this drive can't clone: plain loop from now on
            return e

    def _copy_bytes(self, src, tmp, size):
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


def remove_empty_dirs(top):
    """Delete folders that are now empty, deepest first; keep any that still hold files."""
    for root, _, _ in sorted(os.walk(top), key=lambda w: -len(w[0])):
        try:
            os.rmdir(root)
        except OSError:
            pass
