"""BigMove: copy or move big files and folders, with a live animated view.

Works on Windows and Mac. Start it with:  python bigmove.py
"""
import json
import os
import shutil
import subprocess
import sys
import threading
import time

import webview

import engine
import tray

VERSION = "1.0.6"   # raise the last number each release; after 10 it rolls over (1.0.10 -> 1.1.0)


def resource(*parts):
    """Find bundled files both when run as a script and inside a built .exe/.app."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, *parts)


class Api:
    """Everything the window can ask Python to do.

    Only methods are shared with the window. Everything else starts with "_": the
    window library looks inside every public attribute, and walking into the native
    window object froze the app on Windows (pywebview 6)."""

    def __init__(self):
        self._job = None
        self._window = None
        self._counter = None                 # the counting that runs after a pick
        self._tray = None
        self._hidden = False
        self._quitting = False

    def _dialog(self, kind):
        result = self._window.create_file_dialog(kind)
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

    def precheck(self, src, dst):
        """The quick checks, done before counting, so Start can be pressed at once:
        copying begins while the files are still being counted."""
        err = engine.precheck(src, dst)
        if err:
            return {"error": err}
        if not engine.drive_works(dst):
            return {"error": engine.broken_drive_text(dst)}
        src, dst = os.path.abspath(src), os.path.abspath(dst)
        target = os.path.join(dst, os.path.basename(src.rstrip("\\/")))
        return {"same_drive": engine.same_drive(src, dst), "free": shutil.disk_usage(dst).free,
                "exists": os.path.exists(target), "is_folder": os.path.isdir(src), "target": target}

    def check_start(self, src, dst):
        """Count in the background (several folders at once) so the window stays live.
        The same count is handed to the copy when Start is pressed, so it is never
        done twice. check_status shows progress."""
        if self._counter:
            self._counter["scanner"].cancel.set()
        c = {"src": src, "dst": dst, "info": None, "scanner": engine.Scanner(src)}
        self._counter = c
        return True

    def check_status(self):
        c = self._counter
        if not c:
            return None
        sc = c["scanner"]
        if sc.done and c["info"] is None:
            if isinstance(sc.error, engine.Cancelled):
                return None
            try:
                if sc.error is not None:
                    raise sc.error
                c["info"] = engine.check(c["src"], c["dst"], listing=sc.listing())
            except Exception as e:
                c["info"] = {"error": str(e)}
        info = c["info"]
        took = sc.took if sc.done else time.time() - sc.started
        return {"done": info is not None, "files": sc.files, "bytes": sc.bytes,
                "seconds": round(took, 1), "info": self._public(info) if info else None}

    def _busy(self):
        return bool(self._job) and self._job.state in tray.BUSY

    def start(self, src, dst, mode, clash):
        if self._busy():
            return False
        c = self._counter
        scanner = None
        if c and c["src"] == src and c["dst"] == dst and not c["scanner"].cancel.is_set():
            scanner = c["scanner"]              # counted (or still counting): don't count again
        elif c:
            c["scanner"].cancel.set()
        # ask=True: a file that keeps failing is held and the window asks about it,
        # while the other files keep going.
        self._job = engine.Job(src, dst, mode, clash, ask=True, scanner=scanner)
        threading.Thread(target=self._job.run, daemon=True).start()
        return True

    def status(self):
        return self._job.snapshot() if self._job else None

    def answer(self, qid, choice):
        """A file on hold: "retry" or "skip"."""
        return self._job.answer(int(qid), choice) if self._job else False

    def answer_all(self, choice):
        return self._job.answer_all(choice) if self._job else 0

    def cancel(self):
        if self._job:
            self._job.cancel()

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

    # Only these two addresses can be opened from the About card. The window sends a
    # short name, never an address, so nothing else can be opened through it.
    LINKS = {"linkedin": "https://www.linkedin.com/in/fahimdigital/",
             "github": "https://github.com/Digimo2020/bigmove"}

    def open_link(self, name):
        url = self.LINKS.get(name)
        if not url:
            return False
        import webbrowser
        return bool(webbrowser.open(url))

    # -- tray ----------------------------------------------------------------
    def tray_available(self):
        return self._tray is not None

    def hide_to_tray(self):
        if not self._tray:
            return False
        self._hidden = True
        self._window.hide()
        self._tray.notify("BigMove keeps working here. Point at the icon to see the time left, "
                          "click it to open the window.", "BigMove is in the tray")
        return True

    def _show(self):
        self._hidden = False
        self._window.show()
        try:
            self._window.restore()
        except Exception:
            pass

    def _quit(self):
        """From the tray menu: stop any transfer cleanly, then close."""
        self._quitting = True
        if self._busy():
            self._job.cancel()
            end = time.time() + 10
            while self._busy() and time.time() < end:
                time.sleep(0.1)
        self._window.destroy()

    def _on_closing(self):
        """Closing the window during a transfer hides it in the tray instead."""
        if self._quitting or not self._busy() or not self._tray:
            return True
        self.hide_to_tray()
        return False

    def _start_tray(self):
        if not tray.AVAILABLE:
            return
        try:
            t = tray.Tray(status=self.status, hidden=lambda: self._hidden,
                          on_show=self._show, on_cancel=self.cancel, on_quit=self._quit)
            t.start()
            self._tray = t
        except Exception:
            self._tray = None                # no tray: the app still works as a window

    # -- drag and drop -----------------------------------------------------------
    def dropped(self, paths):
        """Files or folders were dragged onto the window: tell the page what they are."""
        items = [self._describe(p) for p in paths if p and os.path.exists(p)]
        if items:
            self._window.evaluate_js("window.bmDropped(%s)" % json.dumps(items))

    def watch_drops(self):
        """The page itself never sees real paths of dragged files, so Python reads them."""
        from webview.dom import DOMEventHandler

        def on_drop(event):
            files = (event.get("dataTransfer") or {}).get("files") or []
            self.dropped([f.get("pywebviewFullPath") for f in files])

        doc = self._window.dom.document
        doc.events.dragover += DOMEventHandler(lambda e: None, True, False, debounce=500)
        doc.events.drop += DOMEventHandler(on_drop, True, False)


def selftest():
    """Used by the automatic build: proves the packaged app starts, has its window
    files, and can copy and move, without opening a window. Exit code 0 means OK."""
    import tempfile
    try:
        for name in ("index.html", "style.css", "app.js"):
            assert os.path.isfile(resource("ui", name)), "missing ui/" + name
        tray.check()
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
    api._window = webview.create_window(
        "BigMove " + VERSION, resource("ui", "index.html"), js_api=api,
        width=1120, height=800, min_size=(400, 620), background_color="#0d1015")
    api._window.events.loaded += api.watch_drops
    api._window.events.closing += api._on_closing
    api._start_tray()
    try:
        webview.start(debug="--debug" in sys.argv)
    finally:
        if api._tray:
            api._tray.stop()


if __name__ == "__main__":
    main()
