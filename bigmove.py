"""BigMove: copy or move big files and folders, with a live animated view.

Works on Windows and Mac. Start it with:  python bigmove.py
"""
import os
import subprocess
import sys
import threading

import webview

import engine

VERSION = "1.0.2"   # raise the last number each release; after 10 it rolls over (1.0.10 -> 1.1.0)


def resource(*parts):
    """Find bundled files both when run as a script and inside a built .exe/.app."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, *parts)


class Api:
    """Everything the window can ask Python to do."""

    def __init__(self):
        self.job = None
        self.window = None

    def _dialog(self, kind):
        result = self.window.create_file_dialog(kind)
        if not result:
            return None
        path = result[0] if isinstance(result, (list, tuple)) else result
        return self._describe(path)

    def _describe(self, path):
        return {"path": path, "name": os.path.basename(path.rstrip("\\/")) or path,
                "is_folder": os.path.isdir(path), "drive": engine.drive_info(path)}

    def pick_file(self):
        return self._dialog(webview.FileDialog.OPEN)

    def pick_folder(self):
        return self._dialog(webview.FileDialog.FOLDER)

    def check(self, src, dst):
        return engine.check(src, dst)

    def start(self, src, dst, mode, clash):
        if self.job and self.job.state in ("checking", "running", "cleaning"):
            return False
        self.job = engine.Job(src, dst, mode, clash)
        threading.Thread(target=self.job.run, daemon=True).start()
        return True

    def status(self):
        return self.job.snapshot() if self.job else None

    def cancel(self):
        if self.job:
            self.job.cancel()

    def drive(self, path):
        return engine.drive_info(path)

    def reveal(self, path):
        """Show the result in Finder / File Explorer."""
        if not os.path.exists(path):
            path = os.path.dirname(path)
        if sys.platform == "win32":
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", path])
        else:
            subprocess.Popen(["xdg-open", os.path.dirname(path)])

    def version(self):
        return VERSION


def selftest():
    """Used by the automatic build: proves the packaged app starts, has its window
    files, and can copy and move, without opening a window. Exit code 0 means OK."""
    import tempfile
    try:
        for name in ("index.html", "style.css", "app.js"):
            assert os.path.isfile(resource("ui", name)), "missing ui/" + name
        with tempfile.TemporaryDirectory() as t:
            src, dst = os.path.join(t, "a", "Box"), os.path.join(t, "b")
            os.makedirs(os.path.join(src, "sub"))
            os.makedirs(dst)
            data = os.urandom(3_000_000)
            for name in ("one.bin", os.path.join("sub", "two.bin")):
                with open(os.path.join(src, name), "wb") as f:
                    f.write(data)
            job = engine.Job(src, dst, "copy")
            job.run()
            assert job.state == "done", job.message
            with open(os.path.join(dst, "Box", "sub", "two.bin"), "rb") as f:
                assert f.read() == data, "copy differs"
            job = engine.Job(os.path.join(dst, "Box"), os.path.join(t, "a"), "move", "keep")
            job.run()
            assert job.state == "done" and os.path.isdir(os.path.join(t, "a", "Box (2)")), job.message
    except Exception as e:
        try:
            print("SELFTEST FAILED:", e)
        except Exception:
            pass
        return 1
    return 0


def main():
    if "--version" in sys.argv:
        print(VERSION)
        return
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    api = Api()
    api.window = webview.create_window(
        "BigMove " + VERSION, resource("ui", "index.html"), js_api=api,
        width=1120, height=800, min_size=(400, 620), background_color="#0d1015")
    webview.start(debug="--debug" in sys.argv)


if __name__ == "__main__":
    main()
