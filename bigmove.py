"""Digimo Toolbox: copy or move big files and folders, with a live animated view.

Works on Windows and Mac. Start it with:  python bigmove.py
"""
import json
import os
import subprocess
import sys
import threading

import webview

import engine

VERSION = "1.0.4"   # raise the last number each release; after 10 it rolls over (1.0.10 -> 1.1.0)


def resource(*parts):
    """Find bundled files both when run as a script and inside a built .exe/.app."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, *parts)


class Api:
    """Everything the window can ask Python to do."""

    def __init__(self):
        self.job = None
        self.window = None
        self.counter = None                  # the counting that runs after a pick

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

    @staticmethod
    def _public(info):
        return {k: v for k, v in info.items() if not k.startswith("_")}

    def check(self, src, dst):
        return self._public(engine.check(src, dst))

    def check_start(self, src, dst):
        """Count in the background so the window stays live; check_status shows progress."""
        if self.counter:
            self.counter["cancel"].set()
        c = {"src": src, "dst": dst, "files": 0, "bytes": 0, "info": None,
             "cancel": threading.Event()}
        self.counter = c

        def progress(n, b):
            c["files"], c["bytes"] = n, b

        def work():
            try:
                c["info"] = engine.check(src, dst, progress, c["cancel"])
            except engine.Cancelled:
                pass
            except Exception as e:
                c["info"] = {"error": str(e)}
        threading.Thread(target=work, daemon=True).start()
        return True

    def check_status(self):
        c = self.counter
        if not c:
            return None
        info = c["info"]
        return {"done": info is not None, "files": c["files"], "bytes": c["bytes"],
                "info": self._public(info) if info else None}

    def start(self, src, dst, mode, clash):
        if self.job and self.job.state in ("checking", "running", "cleaning"):
            return False
        c = self.counter
        listing = None
        if c and c["src"] == src and c["dst"] == dst and c["info"] and "_listing" in c["info"]:
            listing = c["info"]["_listing"]     # already counted: don't count again
        else:
            if c:
                c["cancel"].set()
        self.job = engine.Job(src, dst, mode, clash, listing)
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

    def dropped(self, paths):
        """Files or folders were dragged onto the window: tell the page what they are."""
        items = [self._describe(p) for p in paths if p and os.path.exists(p)]
        if items:
            self.window.evaluate_js("window.bmDropped(%s)" % json.dumps(items))

    def watch_drops(self):
        """The page itself never sees real paths of dragged files, so Python reads them."""
        from webview.dom import DOMEventHandler

        def on_drop(event):
            files = (event.get("dataTransfer") or {}).get("files") or []
            self.dropped([f.get("pywebviewFullPath") for f in files])

        doc = self.window.dom.document
        doc.events.dragover += DOMEventHandler(lambda e: None, True, False, debounce=500)
        doc.events.drop += DOMEventHandler(on_drop, True, False)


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
        "Digimo Toolbox " + VERSION, resource("ui", "index.html"), js_api=api,
        width=1120, height=800, min_size=(400, 620), background_color="#0d1015")
    api.window.events.loaded += api.watch_drops
    webview.start(debug="--debug" in sys.argv)


if __name__ == "__main__":
    main()
