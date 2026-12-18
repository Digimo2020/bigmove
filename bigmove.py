"""BigMove: copy or move big files and folders, with a live animated view.

Works on Windows and Mac. Start it with:  python bigmove.py
"""
import os
import subprocess
import sys
import threading

import webview

import engine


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

    def platform(self):
        return sys.platform


def main():
    api = Api()
    api.window = webview.create_window(
        "BigMove", resource("ui", "index.html"), js_api=api,
        width=1120, height=800, min_size=(400, 620), background_color="#0d1015")
    webview.start(debug="--debug" in sys.argv)


if __name__ == "__main__":
    main()
