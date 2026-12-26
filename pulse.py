"""Pulse: what is in this computer, how its drives are doing, and what can be cleaned up.

Everything is read on this computer and stays there. Serial numbers are never read, so the list is
safe to send to someone. Nothing is deleted for good: what is cleaned goes to the Trash or Recycle Bin.
"""
import hashlib
import json
import os
import platform
import plistlib
import re
import stat
import subprocess
import sys
import threading
import time
import uuid

import engine

MAC, WINDOWS = sys.platform == "darwin", sys.platform == "win32"
WEEK = 7 * 24 * 3600


def _run(command, timeout=60):
    hidden = {"creationflags": 0x08000000} if WINDOWS else {}          # no black window on Windows
    return subprocess.run(command, capture_output=True, timeout=timeout, **hidden).stdout


def _powershell(script):
    """The answer of a small script as Python data, or {} when Windows gives none."""
    script = ("$ErrorActionPreference='SilentlyContinue'; $ProgressPreference='SilentlyContinue'; "
              "[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + script)
    try:
        return json.loads(_run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script]).decode("utf-8", "replace") or "{}")
    except (OSError, ValueError, subprocess.SubprocessError):
        return {}


def _many(value):
    return [v for v in (value if isinstance(value, list) else [value]) if v]


def _text(value):
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _join(*parts):
    return " · ".join(t for t in map(_text, parts) if t)


def _gb(count):
    return "%g GB" % round(int(count or 0) / 1024 ** 3, 1) if count else ""


# ---------- the computer ----------
def computer():
    """{"groups": [{"title", "rows": [[label, value], ...]}, ...], "links": [name, ...]}"""
    groups, links = (_mac_computer if MAC else _windows_computer if WINDOWS else lambda: ([], []))()
    groups = [{"title": title, "rows": [[label, value] for label, value in rows if value]} for title, rows in groups]
    return {"groups": [g for g in groups if g["rows"]], "links": [[name, address] for name, address in links]}


def _mac_computer():
    try:
        d = json.loads(_run(["system_profiler", "-json", "SPHardwareDataType", "SPDisplaysDataType", "SPPowerDataType"]))
    except (OSError, ValueError, subprocess.SubprocessError):
        d = {}
    hw = (d.get("SPHardwareDataType") or [{}])[0]
    cores = re.match(r"proc (\d+)(?::(\d+):(\d+))?", str(hw.get("number_processors", "")))
    total = cores.group(1) if cores else hw.get("number_processors") if isinstance(hw.get("number_processors"), int) else os.cpu_count()
    parts = [("Computer", [("Model", _join(hw.get("machine_name"), hw.get("machine_model"))),
                           ("System", "macOS " + platform.mac_ver()[0]),
                           ("Firmware", _text(hw.get("boot_rom_version")))]),
             ("Hardware", [("Processor", _join(hw.get("chip_type") or hw.get("cpu_type"), "%s cores" % total if total else "")),
                           ("Memory", _text(hw.get("physical_memory")))])]
    for card in d.get("SPDisplaysDataType") or []:
        parts[1][1].append(("Graphics", _join(card.get("sppci_model") or card.get("_name"),
                                              card.get("sppci_cores") and "%s cores" % card["sppci_cores"], card.get("spdisplays_vram"))))
        for screen in card.get("spdisplays_ndrvs") or []:
            parts[1][1].append(("Display", _join(screen.get("_name"), _text(screen.get("_spdisplays_pixels")).replace(" x ", " × "))))
    for power in d.get("SPPowerDataType") or []:
        health = power.get("sppower_battery_health_info")
        if health:
            parts[1][1].append(("Battery", _join(health.get("sppower_battery_health_maximum_capacity"),
                                                 "%s cycles" % health.get("sppower_battery_cycle_count"))))
    return parts, [("Update", "x-apple.systempreferences:com.apple.Software-Update-Settings.extension"),
                   ("macOS", "https://support.apple.com/102662"), ("Apple", "https://support.apple.com/")]


WINDOWS_SCRIPT = """
function C($n){Get-CimInstance $n}
$day=@{n='Day';e={if($_.DriverDate){$_.DriverDate.ToString('yyyy-MM-dd')}}}
@{
 system=C Win32_ComputerSystem|select Manufacturer,Model,TotalPhysicalMemory
 board=C Win32_BaseBoard|select Manufacturer,Product,Version
 bios=C Win32_BIOS|select Manufacturer,SMBIOSBIOSVersion,@{n='Day';e={if($_.ReleaseDate){$_.ReleaseDate.ToString('yyyy-MM-dd')}}}
 cpu=@(C Win32_Processor|select Name,NumberOfCores,NumberOfLogicalProcessors)
 ram=@(C Win32_PhysicalMemory|select Capacity,Speed,ConfiguredClockSpeed,Manufacturer,PartNumber)
 slots=(C Win32_PhysicalMemoryArray|measure MemoryDevices -Sum).Sum
 gpu=@(C Win32_VideoController|select Name,DriverVersion,$day)
 screen=@(C Win32_VideoController|?{$_.CurrentHorizontalResolution}|select CurrentHorizontalResolution,CurrentVerticalResolution)
 os=C Win32_OperatingSystem|select Caption,BuildNumber,OSArchitecture
 battery=@(C Win32_Battery|select EstimatedChargeRemaining)
 chipset=@(C Win32_PnPEntity|?{$_.Name -match 'chipset'}|select -First 1 -Expand Name)
 trouble=@(C Win32_PnPEntity|?{$_.ConfigManagerErrorCode -gt 0 -and $_.ConfigManagerErrorCode -ne 22 -and $_.ConfigManagerErrorCode -ne 45}|select -First 20 -Expand Name)
 drivers=@(C Win32_PnPSignedDriver|?{$_.DeviceClass -in 'NET','MEDIA','BLUETOOTH' -and $_.DriverProviderName -ne 'Microsoft' -and $_.DeviceName}|select DeviceName,DriverVersion,$day)
}|ConvertTo-Json -Depth 4 -Compress
"""

# maker of the computer or mainboard -> its page with drivers
MAKERS = [("dell", "Dell", "https://www.dell.com/support/home"), ("hewlett|\\bhp\\b", "HP", "https://support.hp.com/drivers"),
          ("lenovo", "Lenovo", "https://pcsupport.lenovo.com/"), ("asus", "ASUS", "https://www.asus.com/support/download-center/"),
          ("micro-star|\\bmsi\\b", "MSI", "https://www.msi.com/support/download"), ("gigabyte", "Gigabyte", "https://www.gigabyte.com/Support"),
          ("asrock", "ASRock", "https://www.asrock.com/support/index.asp"), ("acer", "Acer", "https://www.acer.com/support"),
          ("microsoft", "Surface", "https://support.microsoft.com/surface")]
CHIPS = [("nvidia", "NVIDIA", "https://www.nvidia.com/en-us/drivers/"), ("\\bamd\\b|radeon", "AMD", "https://www.amd.com/en/support/download/drivers.html"),
         ("intel", "Intel", "https://www.intel.com/content/www/us/en/support/detect.html")]


def _windows_computer():
    return windows_parts(_powershell(WINDOWS_SCRIPT))


def windows_parts(d):
    def one(key):
        return (_many(d.get(key)) or [{}])[0]
    system, board, bios, windows = one("system"), one("board"), one("bios"), one("os")
    sticks = _many(d.get("ram"))
    speed = max([int(s.get("ConfiguredClockSpeed") or s.get("Speed") or 0) for s in sticks] or [0])
    used = "%d of %d slots" % (len(sticks), d["slots"]) if sticks and (d.get("slots") or 0) >= len(sticks) else ""
    hard = [("Processor", _join(c.get("Name"), "%s cores" % c["NumberOfCores"] if c.get("NumberOfCores") else "")) for c in _many(d.get("cpu"))]
    hard += [("Memory", _join(_gb(sum(int(s.get("Capacity") or 0) for s in sticks) or system.get("TotalPhysicalMemory")),
                              "%d MHz" % speed if speed else "", used))]
    hard += [("Graphics", _text(g.get("Name"))) for g in _many(d.get("gpu"))]
    hard += [("Display", "%s × %s" % (s["CurrentHorizontalResolution"], s["CurrentVerticalResolution"])) for s in _many(d.get("screen"))]
    hard += [("Mainboard", _join(board.get("Manufacturer"), board.get("Product"))), ("Chipset", _join(*_many(d.get("chipset"))[:1]))]
    hard += [("Battery", "%s%% charged" % b["EstimatedChargeRemaining"]) for b in _many(d.get("battery")) if b.get("EstimatedChargeRemaining")]
    drivers = [("Graphics", _join(g.get("Name"), g.get("DriverVersion"), g.get("Day"))) for g in _many(d.get("gpu")) if g.get("DriverVersion")]
    drivers += [("Device", _join(v.get("DeviceName"), v.get("DriverVersion"), v.get("Day"))) for v in _many(d.get("drivers"))[:12]]
    drivers += [("Problem", _text(name)) for name in _many(d.get("trouble"))]
    parts = [("Computer", [("Model", _join(system.get("Manufacturer"), system.get("Model"))),
                           ("System", _join(windows.get("Caption"), windows.get("BuildNumber"), windows.get("OSArchitecture"))),
                           ("BIOS", _join(bios.get("Manufacturer"), bios.get("SMBIOSBIOSVersion"), bios.get("Day")))]),
             ("Hardware", hard), ("Drivers", drivers)]
    makers = _join(system.get("Manufacturer"), board.get("Manufacturer")).lower()
    chips = _join(*[g.get("Name") for g in _many(d.get("gpu"))], *[c.get("Name") for c in _many(d.get("cpu"))]).lower()
    links = [("Update", "ms-settings:windowsupdate"), ("Windows 11", "https://www.microsoft.com/software-download/windows11")]
    links += [(name, address) for pattern, name, address in MAKERS if re.search(pattern, makers)]
    links += [(name, address) for pattern, name, address in CHIPS if re.search(pattern, chips)]
    return parts, links


# ---------- the drives ----------
def drives():
    """One entry for each drive with files on it, with the health its maker's own check (SMART) reports."""
    return (_mac_drives if MAC else _windows_drives if WINDOWS else lambda: [])()


def _verdict(status, wear, errors):
    """"good", "watch", "bad", or "" when the drive does not tell (many USB boxes do not)."""
    if status == "bad":
        return "bad"
    if (wear or 0) >= 90 or (errors or 0) > 0 or status == "watch":
        return "watch"
    return "good" if status == "good" else ""


def _drive(top, model="", kind="", status="", wear=None, temperature=None, hours=None, errors=None):
    info = engine.drive_info(top)
    if not info or not info["total"]:
        return None
    return dict(info, model=_text(model), kind=kind, health=_verdict(status, wear, errors), wear=wear,
                temperature=temperature if temperature and 0 < temperature < 120 else None, hours=hours or None, errors=errors)


def _mac_drives():
    def ask(what):
        try:
            return plistlib.loads(_run(["diskutil", "info", "-plist", what], 15))
        except (OSError, ValueError, subprocess.SubprocessError, plistlib.InvalidFileException):
            return {}
    tops = ["/"] + sorted("/Volumes/" + n for n in os.listdir("/Volumes") if os.path.ismount("/Volumes/" + n))
    whole, out = {}, []
    for top in tops:
        d = ask(top)
        if not d or d.get("BusProtocol") == "Disk Image" or d.get("VirtualOrPhysical") == "Virtual" and not d.get("APFSPhysicalStores"):
            continue
        stores = d.get("APFSPhysicalStores") or [{}]
        part = stores[0].get("APFSPhysicalStore") or d.get("ParentWholeDisk") or ""
        disk = re.match(r"disk\d+", part)
        disk = disk.group(0) if disk else ""
        if disk and disk not in whole:
            whole[disk] = ask(disk)
        w = whole.get(disk, {})
        keys = w.get("SMARTDeviceSpecificKeysMayVaryNotGuaranteed") or {}
        kelvin = keys.get("TEMPERATURE")
        out.append(_drive(top, w.get("MediaName"), {True: "SSD", False: "Hard drive"}.get(w.get("SolidState"), ""),
                          {"Verified": "good", "Failing": "bad"}.get(w.get("SMARTStatus"), ""), keys.get("PERCENTAGE_USED"),
                          kelvin - 273 if kelvin else None, keys.get("POWER_ON_HOURS_0"), keys.get("MEDIA_ERRORS_0")))
    return [d for d in out if d]


DRIVES_SCRIPT = """
$disks=@(Get-PhysicalDisk|%{$c=$_|Get-StorageReliabilityCounter
 [pscustomobject]@{Id="$($_.DeviceId)";Name=$_.FriendlyName;Kind="$($_.MediaType)";Health="$($_.HealthStatus)";Wear=$c.Wear;Temperature=$c.Temperature;Hours=$c.PowerOnHours;Errors=$c.ReadErrorsUncorrected}})
$parts=@(Get-Partition|?{$_.DriveLetter}|%{[pscustomobject]@{Letter="$($_.DriveLetter)";Id="$($_.DiskNumber)"}})
@{disks=$disks;parts=$parts}|ConvertTo-Json -Depth 4 -Compress
"""


def _windows_drives():
    import ctypes
    letters = [chr(65 + i) for i in range(26) if ctypes.windll.kernel32.GetLogicalDrives() >> i & 1]
    tops = [c + ":\\" for c in letters if ctypes.windll.kernel32.GetDriveTypeW(c + ":\\") in (2, 3)]
    return windows_drives(_powershell(DRIVES_SCRIPT), tops)


def windows_drives(d, tops):
    disks = {x.get("Id"): x for x in _many(d.get("disks"))}
    where = {x.get("Letter"): x.get("Id") for x in _many(d.get("parts"))}
    out = []
    for top in tops:
        x = disks.get(where.get(top[0]), {})
        try:
            out.append(_drive(top, x.get("Name"), {"SSD": "SSD", "HDD": "Hard drive"}.get(x.get("Kind"), ""),
                              {"Healthy": "good", "Warning": "watch", "Unhealthy": "bad"}.get(x.get("Health"), ""),
                              x.get("Wear"), x.get("Temperature"), x.get("Hours"), x.get("Errors")))
        except OSError:                          # an empty card reader
            pass
    return [d for d in out if d]


# ---------- speed ----------
BLOCK = 8 * 1024 * 1024
SECONDS = 3.0
LIMIT = 1024 ** 3


def speed(top):
    """Bytes per second for writing and reading one big file, past the memory of the system. The file is always removed."""
    folder = os.path.expanduser("~") if engine.same_drive(top, os.path.expanduser("~")) else top
    if engine.drive_info(folder)["free"] < 2 * LIMIT:
        raise ValueError("There is not enough free space to test this drive.")
    path = os.path.join(folder, ".digimo-speed-%s.tmp" % uuid.uuid4().hex)
    try:
        return (_windows_speed if WINDOWS else _unix_speed)(path)
    except PermissionError:
        raise ValueError("This drive does not let the app write, so it cannot be tested.")
    finally:
        if os.path.exists(path):
            os.remove(path)


def _timed(step):
    done, start = 0, time.perf_counter()
    while done < LIMIT and time.perf_counter() - start < SECONDS:
        n = step()
        if not n:
            break
        done += n
    return done, start


def _unix_speed(path):
    data = os.urandom(BLOCK)

    def direct(f):
        if MAC:
            import fcntl
            fcntl.fcntl(f, 48, 1)                # F_NOCACHE: the drive itself, not the memory
    f = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        direct(f)
        done, start = _timed(lambda: os.write(f, data))
        os.fsync(f)
        write = done / (time.perf_counter() - start)
    finally:
        os.close(f)
    f = os.open(path, os.O_RDONLY)
    try:
        direct(f)
        done, start = _timed(lambda: len(os.read(f, BLOCK)))
        return {"write": write, "read": done / (time.perf_counter() - start)}
    finally:
        os.close(f)


def _windows_speed(path):
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype = wintypes.HANDLE
    k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    k.VirtualAlloc.restype = ctypes.c_void_p
    k.VirtualAlloc.argtypes = [ctypes.c_void_p, ctypes.c_size_t, wintypes.DWORD, wintypes.DWORD]
    k.VirtualFree.argtypes = [ctypes.c_void_p, ctypes.c_size_t, wintypes.DWORD]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    for call in (k.WriteFile, k.ReadFile):
        call.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
    room = k.VirtualAlloc(None, BLOCK, 0x3000, 0x04)       # reading past the memory needs an aligned buffer
    ctypes.memmove(room, os.urandom(BLOCK), BLOCK)

    def run(access, create, flags, call):
        h = k.CreateFileW(path, access, 0, None, create, flags, None)
        if h in (None, wintypes.HANDLE(-1).value):
            raise ctypes.WinError(ctypes.get_last_error())
        count = wintypes.DWORD()

        def step():
            if not call(h, room, BLOCK, ctypes.byref(count), None):
                raise ctypes.WinError(ctypes.get_last_error())
            return count.value
        try:
            done, start = _timed(step)
            return done / (time.perf_counter() - start)
        finally:
            k.CloseHandle(h)
    try:
        return {"write": run(0x40000000, 1, 0x20000000 | 0x80000000, k.WriteFile),
                "read": run(0x80000000, 3, 0x20000000, k.ReadFile)}
    finally:
        k.VirtualFree(room, 0, 0x8000)


# ---------- cleaning ----------
def has_bin(path):
    """USB sticks and network drives have no Recycle Bin on Windows."""
    if not WINDOWS:
        return True
    import ctypes
    return ctypes.windll.kernel32.GetDriveTypeW(os.path.splitdrive(os.path.abspath(path))[0] + "\\") == 3


def trash(path):
    """Move one file or folder to the Trash or Recycle Bin. Raises OSError when it stays where it is."""
    path = os.path.abspath(path)
    if MAC:
        import Foundation
        ok, _, error = Foundation.NSFileManager.defaultManager().trashItemAtURL_resultingItemURL_error_(
            Foundation.NSURL.fileURLWithPath_(path), None, None)
        if not ok:
            raise OSError(str(error.localizedDescription()) if error else "it could not be moved")
        return
    if not WINDOWS:
        raise OSError("there is no Trash on this system")
    import ctypes
    from ctypes import wintypes
    if not has_bin(path):
        raise OSError("this drive has no Recycle Bin")         # Windows would delete it for good

    class Operation(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND), ("func", wintypes.UINT), ("src", ctypes.c_void_p), ("dst", wintypes.LPCWSTR), ("flags", ctypes.c_ushort),
                    ("stopped", wintypes.BOOL), ("names", ctypes.c_void_p), ("title", wintypes.LPCWSTR)]
    source = ctypes.create_unicode_buffer(path + "\0")         # the list of files ends with two zeros
    # keep an undo, ask nothing, show nothing, but do warn when something is too big for the Recycle Bin
    op = Operation(None, 3, ctypes.cast(source, ctypes.c_void_p), None, 0x40 | 0x10 | 0x4 | 0x400 | 0x4000, False, None, None)
    result = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    if result or op.stopped or os.path.lexists(path):
        raise OSError("another program is using it")


def junk_places():
    """Folders where programs keep files they can make again: [(name, folder), ...]."""
    home = os.path.expanduser("~")
    if MAC:
        return [("Caches", home + "/Library/Caches"), ("Logs", home + "/Library/Logs"), ("Temporary", os.environ.get("TMPDIR") or "")]
    if WINDOWS:
        local = os.environ.get("LOCALAPPDATA") or os.path.join(home, "AppData", "Local")
        web = [os.path.join(local, *maker, "User Data", "Default", kind) for maker in (("Google", "Chrome"), ("Microsoft", "Edge"))
               for kind in ("Cache", "Code Cache")]
        return ([("Temporary", os.environ.get("TEMP") or os.path.join(local, "Temp")), ("Logs", os.path.join(local, "CrashDumps")),
                 ("Logs", os.path.join(local, "Microsoft", "Windows", "WER", "ReportArchive"))] + [("Caches", w) for w in web])
    return []


def _leave(name):
    """macOS keeps its own things under com.apple; _MEI is the folder an open app like this one runs from."""
    return name.startswith(("com.apple.", "_MEI", ".")) or name in ("CloudKit", "FamilyCircle", "GeoServices", "TemporaryItems")


def _files(folder, stop):
    """Every real file below a folder. Links and what cannot be opened are left out."""
    todo = [folder]
    while todo:
        if stop.is_set():
            raise engine.Cancelled()
        try:
            with os.scandir(todo.pop()) as entries:
                for e in entries:
                    try:
                        if e.is_dir(follow_symlinks=False):
                            todo.append(e.path)
                        elif e.is_file(follow_symlinks=False):
                            yield e, e.stat(follow_symlinks=False)
                    except OSError:
                        pass
        except OSError:
            pass


def find_junk(progress, stop, places=None, now=None):
    """Things in those folders that nothing has changed for a week, by kind."""
    now, kinds = now or time.time(), {}
    seen = size = 0
    for kind, folder in junk_places() if places is None else places:
        try:
            names = sorted(os.listdir(folder)) if folder else []
        except OSError:
            continue
        for name in names:
            path = os.path.join(folder, name)
            if _leave(name) or os.path.islink(path):
                continue
            try:
                total, newest = 0, os.lstat(path).st_mtime
                if os.path.isdir(path):
                    for _, st in _files(path, stop):
                        total, newest, seen = total + st.st_size, max(newest, st.st_mtime), seen + 1
                        if not seen % 200:
                            progress(seen, size + total)
                else:
                    total, seen = os.lstat(path).st_size, seen + 1
            except OSError:
                continue
            if total and now - newest > WEEK:
                size += total
                k = kinds.setdefault(kind, {"name": kind, "bytes": 0, "paths": []})
                k["bytes"] += total
                k["paths"].append((path, total))
        progress(seen, size)
    return sorted(kinds.values(), key=lambda k: -k["bytes"])


# folders that look like one file to people, or belong to a program: taking a file out would break them
WHOLE = re.compile(r"\.(app|bundle|framework|photoslibrary|musiclibrary|tvlibrary|imovielibrary|fcpbundle|logicx|band|lrdata|xcodeproj|pkg)$", re.I)
SKIP = {"node_modules", "__pycache__", "$recycle.bin", "system volume information", "library", "appdata", "windows", "program files", "program files (x86)"}
SMALLEST = 4096


def _only_online(st):
    """A file that is still in iCloud or OneDrive. Reading it would download it."""
    return bool(getattr(st, "st_flags", 0) & 0x40000000 or getattr(st, "st_file_attributes", 0) & (0x400000 | 0x1000))


def _digest(path, whole, stop):
    h = hashlib.blake2b(digest_size=20)
    with open(path, "rb") as f:
        while True:
            block = f.read(1024 * 1024 if whole else 65536)
            if stop.is_set():
                raise engine.Cancelled()
            h.update(block)
            if not whole or not block:
                return h.digest()


def find_twins(folder, progress, stop):
    """Files with exactly the same content: [{"bytes", "files": [{"path", "mtime"}, ...]}, ...], oldest first in each group."""
    by_size, seen, size, inodes = {}, 0, 0, set()
    todo = [folder]
    while todo:
        if stop.is_set():
            raise engine.Cancelled()
        try:
            entries = list(os.scandir(todo.pop()))
        except OSError:
            continue
        for e in entries:
            try:
                if e.name.startswith(".") or e.is_symlink():
                    continue
                if e.is_dir(follow_symlinks=False):
                    if not WHOLE.search(e.name) and e.name.lower() not in SKIP:
                        todo.append(e.path)
                    continue
                st = os.stat(e.path)                         # os.stat, because Windows leaves some numbers out of e.stat()
            except OSError:
                continue
            if not stat.S_ISREG(st.st_mode) or st.st_size < SMALLEST or _only_online(st):
                continue
            if st.st_ino and (st.st_dev, st.st_ino) in inodes:
                continue                                     # two names for one file take no extra space
            inodes.add((st.st_dev, st.st_ino))
            seen, size = seen + 1, size + st.st_size
            by_size.setdefault(st.st_size, []).append((e.path, st.st_mtime))
            if not seen % 100:
                progress(seen, size)
    groups = [(n, files) for n, files in by_size.items() if len(files) > 1]
    for whole in (False, True):                              # the first part of each file, then all of it
        left = []
        for n, files in groups:
            same = {}
            for path, mtime in files:
                try:
                    same.setdefault(_digest(path, whole, stop), []).append((path, mtime))
                except OSError:
                    pass
            left += [(n, f) for f in same.values() if len(f) > 1]
        groups = left
    groups.sort(key=lambda g: -g[0] * (len(g[1]) - 1))
    return [{"bytes": n, "files": [{"path": p, "mtime": m} for p, m in sorted(files, key=lambda f: (f[1], len(f[0])))]} for n, files in groups]


class Cleaner:
    """One search at a time, and only what that search found can be moved to the Trash."""

    def __init__(self):
        self.now = None

    def start(self, folder=None):
        self.stop()
        run = {"folder": folder, "files": 0, "bytes": 0, "stop": threading.Event(), "found": None, "error": None}

        def progress(files, size):
            run["files"], run["bytes"] = files, size

        def work():
            try:
                run["found"] = find_twins(folder, progress, run["stop"]) if folder else find_junk(progress, run["stop"])
            except engine.Cancelled:
                run["error"] = "Stopped"
            except Exception as e:
                run["error"] = str(e)
        self.now = run
        run["thread"] = threading.Thread(target=work, daemon=True)
        run["thread"].start()

    def stop(self):
        if self.now:
            self.now["stop"].set()

    def status(self):
        run = self.now
        if not run:
            return None
        out = {"done": run["found"] is not None or run["error"] is not None, "files": run["files"], "bytes": run["bytes"], "error": run["error"]}
        if run["found"] is not None:
            out["found"] = [dict(g, count=len(g["paths"]), paths=None) if "paths" in g else g for g in run["found"][:200]]
            out["more"] = max(0, len(run["found"]) - 200)
        return out

    def clean_junk(self, names):
        """Move the chosen kinds. {"moved", "bytes", "kept"}"""
        out = {"moved": 0, "bytes": 0, "kept": 0}
        for kind in list(self.now["found"] or []) if self.now and not self.now["folder"] else []:
            if kind["name"] not in names:
                continue
            for path, size in kind["paths"]:
                if self._move(path, out):
                    out["bytes"] += size
                elif os.path.lexists(path):
                    out["kept"] += 1
            self.now["found"].remove(kind)
        return out

    def clean_twins(self, paths):
        """Move the chosen copies. One copy of each file always stays, and a file that changed since the search stays too."""
        out, wanted = {"moved": 0, "bytes": 0, "kept": 0}, set(paths)
        for group in list(self.now["found"] or []) if self.now and self.now["folder"] else []:
            chosen = [f for f in group["files"] if f["path"] in wanted]
            rest = [f for f in group["files"] if f["path"] not in wanted and self._same(f, group["bytes"])]
            if chosen and not rest:
                out["kept"] += len(chosen)
                continue
            for f in chosen:
                if self._same(f, group["bytes"]) and self._move(f["path"], out):
                    out["bytes"] += group["bytes"]
                    group["files"].remove(f)
                elif os.path.exists(f["path"]):
                    out["kept"] += 1
            if len(group["files"]) < 2:
                self.now["found"].remove(group)
        return out

    @staticmethod
    def _same(f, size):
        try:
            st = os.stat(f["path"])
            return st.st_size == size and st.st_mtime == f["mtime"]
        except OSError:
            return False

    @staticmethod
    def _move(path, out):
        try:
            trash(path)
            out["moved"] += 1
            return True
        except OSError:
            return False
