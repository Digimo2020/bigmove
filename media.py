"""Depot: a library of pictures, videos and sound, kept in one folder on this computer.

Adding a file copies it; the original is never changed or removed. Nothing is sent anywhere, and
nothing is ever deleted from here: the folder is an ordinary one that the user can open.
"""
import filecmp
import os
import shutil

import capture

FOLDER_NAME = "Digimo Toolbox Media"
KINDS = {
    "picture": (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".heic", ".svg"),
    "video": (".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi", ".wmv"),
    "audio": (".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".aif", ".aiff"),
}
PART = ".digimo-part"            # a copy in progress; it gets its real name only when complete


def folder():
    return os.path.join(capture.pictures_folder(), FOLDER_NAME)


def kind(name):
    """"picture", "video", "audio", or None for any other file."""
    ext = os.path.splitext(name)[1].lower()
    return next((k for k, exts in KINDS.items() if ext in exts), None)


def _usable(name):
    return not name.startswith(".") and kind(name) is not None


def items(where=None):
    """Everything in the library, the last added first."""
    found = []
    try:
        with os.scandir(where or folder()) as entries:
            for e in entries:
                if _usable(e.name) and e.is_file():
                    st = e.stat()
                    found.append({"path": e.path, "name": e.name, "kind": kind(e.name), "bytes": st.st_size, "added": st.st_ctime})
    except FileNotFoundError:
        pass
    return sorted(found, key=lambda i: (-i["added"], i["name"]))


def _files(paths):
    """The files to add. A folder gives every media file inside it."""
    for p in paths:
        if os.path.isdir(p):
            for root, dirs, names in os.walk(p):
                dirs.sort()
                yield from (os.path.join(root, n) for n in sorted(names) if _usable(n))
        else:
            yield p


def _place(src, where):
    """A free name for src in the library, or None when the same file is already there."""
    stem, ext = os.path.splitext(os.path.basename(src))
    path, n = os.path.join(where, stem + ext), 2
    while os.path.exists(path):
        if filecmp.cmp(src, path, shallow=False):
            return None
        path = os.path.join(where, "%s (%d)%s" % (stem, n, ext))
        n += 1
    return path


def add(paths, where=None):
    """Copy files into the library: {"added": n, "same": n, "skipped": [{"name", "why"}]}.
    One bad file does not stop the rest."""
    where = where or folder()
    os.makedirs(where, exist_ok=True)
    out = {"added": 0, "same": 0, "skipped": []}
    for src in list(_files(paths)):          # listed first: the library itself may be inside a dropped folder
        name = os.path.basename(src)
        if not _usable(name):
            out["skipped"].append({"name": name, "why": "not a picture, video or sound"})
            continue
        part = None
        try:
            path = _place(src, where)
            if path is None:
                out["same"] += 1
                continue
            part = path + PART
            shutil.copy2(src, part)
            if os.path.getsize(part) != os.path.getsize(src):
                raise OSError("the copy is not complete")
            os.replace(part, path)
            out["added"] += 1
        except OSError as e:
            if part and os.path.exists(part):
                os.remove(part)
            out["skipped"].append({"name": name, "why": e.strerror or str(e)})
    return out
