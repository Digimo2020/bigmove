"""Digimo Toolbox: copy or move big files and folders, with a live animated view.

Works on Windows and Mac. Start it with:  python bigmove.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import uuid
import webbrowser

import webview

import capture
import colors
import engine
import imagebatch
import imagetool
import jobqueue
import account
import links
import media
import pdftool
import pulse
import lang
import settings
import stash
import tray

if sys.platform == "darwin":
    import tray_mac

VERSION = "1.2.1"   # raise the last number each release; after 10 it rolls over (1.0.10 -> 1.1.0)


def resource(*parts):
    """Find bundled files both when run as a script and inside a built .exe/.app."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, *parts)


class Api:
    """Everything the window can ask Python to do."""

    def __init__(self):
        self.queue = jobqueue.JobQueue(self._make_job)   # copy / move jobs, one after the other
        self._window = None
        self._tray = None                    # the tray icon, for its small notes
        self.counter = None                  # the counting that runs after a pick
        self._capture_lock = threading.Lock()
        self._img = None                     # the picture open in the Image tool
        self._img_path = None                # its file, or None when it came from the clipboard
        self._img_stem = "picture"
        self.batch = imagebatch.Batch()      # the folder convert of the Image tool
        self._pdf = None                     # the PDF that is open in the PDF tool
        self._cleaner = pulse.Cleaner()      # the search for temporary files and copies in Pulse
        self._pulse_links = {}
        self._stamps = {}                    # its signatures and logos: id -> Pillow picture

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

    @staticmethod
    def _make_job(item):
        return engine.Job(item["src"], item["dst"], item["mode"], item["clash"], item.get("listing"))

    def queue_add(self, src, dst, mode, clash, meta=None):
        """Start the job now if nothing runs, otherwise put it at the end of the line.
        meta is the window's own note about the job (names, sizes) and is handed back in status()."""
        item = {"src": src, "dst": dst, "mode": mode, "clash": clash, "meta": meta or {}}
        if not self.queue.busy():
            c = self.counter
            if c and c["src"] == src and c["dst"] == dst and c["info"] and "_listing" in c["info"]:
                item["listing"] = c["info"]["_listing"]     # already counted: don't count again
            elif c:
                c["cancel"].set()
        job_id, started = self.queue.add(item)
        return {"id": job_id, "started": started}

    def start(self, src, dst, mode, clash, meta=None):
        """Start at once. False if something is already running (use queue_add to wait in line)."""
        if self.queue.busy():
            return False
        return bool(self.queue_add(src, dst, mode, clash, meta)["started"])

    def queue_remove(self, job_id):
        return self.queue.remove(job_id)

    def queue_clear(self):
        return self.queue.clear()

    def status(self):
        return self.queue.status()

    def cancel(self):
        """Stop the running job. Jobs waiting in line then go on."""
        self.queue.cancel()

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

    # ---------- screen capture tab ----------
    def _capture_folder(self):
        return settings.load()["capture_folder"] or capture.default_folder()

    def capture_info(self):
        """Everything the Screen capture tab shows."""
        s = settings.load()
        folder = s["capture_folder"] or capture.default_folder()
        items = []
        for r in capture.recent(folder, 30):
            r["thumb"] = capture.thumbnail(r["path"])
            items.append(r)
        return {"folder": folder, "clipboard": s["capture_clipboard"], "notes": s["capture_notes"], "notesOk": sys.platform == "win32",
                "recent": items,
                "startup": s["start_with_windows"] if tray.supported()
                else tray_mac.starts_at_login() if sys.platform == "darwin" else None,
                "mac": sys.platform == "darwin",
                "area": sys.platform in ("win32", "darwin")}

    def capture_now(self, kind):
        """kind = "full" or "area". The window hides while the picture is taken."""
        if not self._capture_lock.acquire(blocking=False):
            return {"error": "A capture is already running."}
        try:
            return self._capture(kind, show_after=True)
        finally:
            self._capture_lock.release()

    def capture_from_tray(self, kind, window_was_open):
        """Tray double-click or menu. The window hides only if it was open, and comes
        back afterwards; a small note from the tray says what happened."""
        if not self._capture_lock.acquire(blocking=False):
            return
        try:
            r = self._capture(kind, show_after=window_was_open)
        finally:
            self._capture_lock.release()
        t = self._tray
        if r.get("cancelled"):
            return
        if t:
            if not r.get("path"):
                t.notify(lang.t("Snap failed"), lang.t(r.get("error") or "Unknown problem"), error=True)
            else:
                name = os.path.basename(r["path"])
                t.notify(lang.t("Picture saved and copied" if r.get("copied") else "Picture saved"),
                         name + ("  -  " + lang.t("paste it with Ctrl+V") if r.get("copied") else "")
                         + ("\n" + lang.t("Not copied: " + r["error"]) if r.get("error") else "")
                         + "\n" + lang.t("Click here to open it."), r["path"], error=bool(r.get("error")))
        if r.get("path") and self._window:
            try:
                self._window.evaluate_js("window.bmCaptured && window.bmCaptured(%s)" % json.dumps(r["path"]))
            except Exception:
                pass

    def _capture(self, kind, show_after):
        import time
        if sys.platform == "darwin" and not tray_mac.screen_allowed():
            return {"path": None, "copied": False, "cancelled": False,
                    "error": "macOS does not let Digimo Toolbox see the screen yet. Open System Settings, "
                             "Privacy & Security, Screen Recording, switch on Digimo Toolbox, then quit and open it again."}
        win = self._window
        was_open = win is not None and show_after
        if was_open:
            win.hide()
            time.sleep(0.35)                 # let Windows finish fading the window out
        try:
            folder = self._capture_folder()
            cfg = settings.load()
            clip = cfg["capture_clipboard"]
            if kind == "area":
                r = capture.capture_area(folder, clip, notes=cfg["capture_notes"])
            else:
                r = capture.capture_full_screen(folder, clip)
        except Exception as e:
            r = {"path": None, "copied": False, "cancelled": False, "error": str(e)}
        finally:
            if was_open:
                win.show()
        return r

    # ---------- color picker tab ----------
    def color_info(self):
        s = settings.load()
        return {"copy": s["color_copy"], "saved": s["colors_saved"], "recent": s["colors_recent"],
                "area": sys.platform in ("win32", "darwin")}

    def color_describe(self, text):
        """Details for a colour typed or pasted by the user: HEX, rgb(...) or a colour name."""
        rgb = colors.parse(text)
        return colors.describe(rgb) if rgb else None

    def color_pick(self):
        """The window hides, the screen freezes, the user clicks one pixel."""
        if not self._capture_lock.acquire(blocking=False):
            return {"error": "A capture is already running."}
        try:
            return self._pick_color(show_after=True)
        finally:
            self._capture_lock.release()

    def _pick_color(self, show_after):
        import time
        win = self._window
        was_open = win is not None and show_after
        if was_open:
            win.hide()
            time.sleep(0.35)
        try:
            if sys.platform == "win32":
                import picker_win
                r = picker_win.pick_color_own_thread(capture.grab_full_screen())
            elif sys.platform == "darwin":
                rgb = tray_mac.pick_color()
                r = (None, None, rgb) if rgb else None      # macOS does not say where the click was
            else:
                return {"error": "Picking from the screen is not supported on this system yet."}
        except Exception as e:
            return {"error": str(e)}
        finally:
            if was_open:
                win.show()
        if not r:
            return {"cancelled": True}
        x, y, rgb = r
        d = colors.describe(rgb)
        s = settings.load()
        recent = [d["hex"]] + [c for c in s["colors_recent"] if c != d["hex"]]
        settings.save({"colors_recent": recent[:16]})
        d["copied"] = False
        if s["color_copy"]:
            d["copied"] = capture.copy_text(d["hex"]) is None
        d["at"] = [x, y]
        return d

    def color_from_tray(self, window_was_open):
        """Tray menu: pick a colour, copy its HEX, and say so with a small note."""
        if not self._capture_lock.acquire(blocking=False):
            return
        try:
            d = self._pick_color(show_after=window_was_open)
        finally:
            self._capture_lock.release()
        if d.get("cancelled"):
            return
        t = self._tray
        if d.get("error"):
            if t:
                t.notify(lang.t("Hue failed"), lang.t(d["error"]), error=True)
            return
        if t:
            t.notify(lang.t("Color " + d["hex"] + (" copied" if d["copied"] else "")),
                     d["name"] + "  -  " + d["formats"][1]["value"]
                     + ("\n" + lang.t("Paste it with Ctrl+V.") if d["copied"] else ""))
        if self._window:
            try:
                self._window.evaluate_js("window.bmColorPicked && window.bmColorPicked(%s)" % json.dumps(d))
            except Exception:
                pass

    def color_save(self, hex_code, on=True):
        """Keep (or remove) a colour in the saved list."""
        rgb = colors.parse(hex_code)
        if not rgb:
            return None
        h = colors.to_hex(rgb)
        saved = [c for c in settings.load()["colors_saved"] if c != h]
        if on:
            saved.insert(0, h)
        return settings.save({"colors_saved": saved[:200]})["colors_saved"]

    def color_clear_recent(self):
        settings.save({"colors_recent": []})
        return []

    def color_copy_text(self, text):
        """Copy any value (a HEX, an rgb(...) line) to the clipboard. Returns None or an error."""
        return capture.copy_text(str(text))

    def set_color_copy(self, on):
        settings.save({"color_copy": bool(on)})
        return bool(on)

    def capture_pick_folder(self):
        result = self._window.create_file_dialog(webview.FileDialog.FOLDER,
                                                 directory=self._capture_folder())
        if not result:
            return None
        path = result[0] if isinstance(result, (list, tuple)) else result
        settings.save({"capture_folder": path})
        return path

    def capture_default_folder(self):
        settings.save({"capture_folder": None})
        return capture.default_folder()

    def capture_open_folder(self):
        folder = self._capture_folder()
        os.makedirs(folder, exist_ok=True)
        self._open(folder)

    def open_file(self, path):
        if os.path.exists(path):
            self._open(path)

    @staticmethod
    def _open(path):
        if sys.platform == "win32":
            os.startfile(path)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])

    # ---------- image tool tab ----------
    def _image_loaded(self, img, fmt, size, path, stem):
        self._img, self._img_path, self._img_stem = img, path, stem
        return {"name": os.path.basename(path) if path else stem, "width": img.width, "height": img.height,
                "format": fmt, "bytes": size, "bytes_text": imagetool.human_size(size),
                "has_alpha": imagetool.has_alpha(img), "path": path, "pasted": path is None,
                "preview": imagetool.preview(img)}

    def image_open(self, path):
        """Open a picture from a file (a button, or a drop on the window)."""
        try:
            if not path or not os.path.isfile(path):
                return {"error": "That is not a picture file."}
            if not imagetool.is_picture_name(path):
                return {"error": "I cannot open that kind of file. Try a PNG, JPG, WebP, BMP, GIF or TIFF picture."}
            img, fmt, size = imagetool.load(path)
            return self._image_loaded(img, fmt, size, path, os.path.splitext(os.path.basename(path))[0])
        except Exception as e:
            return {"error": "Could not open the picture: %s" % e}

    def image_open_dialog(self):
        types = (lang.t("Pictures") + " (*.png;*.jpg;*.jpeg;*.webp;*.bmp;*.gif;*.tif;*.tiff;*.ico)", lang.t("All files") + " (*.*)")
        result = self._window.create_file_dialog(webview.FileDialog.OPEN, file_types=types)
        if not result:
            return None
        return self.image_open(result[0] if isinstance(result, (list, tuple)) else result)

    def image_paste(self):
        """Take the picture that is on the clipboard (a copied picture, or a copied picture file)."""
        try:
            from PIL import ImageGrab
            got = ImageGrab.grabclipboard()
        except Exception as e:
            return {"error": "Could not read the clipboard: %s" % e}
        if isinstance(got, list):
            for f in got:
                if imagetool.is_picture_name(f):
                    return self.image_open(f)
            return {"error": "The clipboard has files, but no picture."}
        if got is None:
            return {"error": "There is no picture on the clipboard. Copy one first, then press Paste."}
        img = imagetool.clean(got.copy())
        return self._image_loaded(img, "PNG", None, None, imagetool.stamp_name())

    def _image_render(self, opts):
        if self._img is None:
            raise ValueError("Open a picture first.")
        opts = opts or {}
        return imagetool.render(self._img, opts.get("crop"), opts.get("resize"))

    def image_estimate(self, opts):
        """Size of the result, and about how big its file will be."""
        try:
            out = self._image_render(opts)
            est = imagetool.estimate(out, (opts or {}).get("format", "png"), (opts or {}).get("quality", 90))
            return {"width": out.width, "height": out.height, "bytes": est, "bytes_text": imagetool.human_size(est)}
        except Exception as e:
            return {"error": str(e)}

    def _image_folder(self):
        if self._img_path:
            folder = os.path.dirname(self._img_path)
            if os.access(folder, os.W_OK):
                return folder
        return os.path.join(capture.pictures_folder(), "Digimo Toolbox Images")

    def image_save(self, opts):
        """Save the result as a NEW file next to the original (never over it)."""
        try:
            out = self._image_render(opts)
            fmt = (opts or {}).get("format", "png")
            data = imagetool.encode(out, fmt, (opts or {}).get("quality", 90))
            folder = self._image_folder()
            try:
                path = imagetool.save_new(data, folder, self._img_stem, fmt)
            except OSError:
                folder = os.path.join(capture.pictures_folder(), "Digimo Toolbox Images")
                path = imagetool.save_new(data, folder, self._img_stem, fmt)
            return {"path": path, "name": os.path.basename(path), "folder": folder,
                    "width": out.width, "height": out.height, "bytes": len(data),
                    "bytes_text": imagetool.human_size(len(data)),
                    "next_to_original": bool(self._img_path and os.path.dirname(self._img_path) == folder)}
        except Exception as e:
            return {"error": str(e)}

    def image_copy(self, opts):
        """Copy the result to the clipboard, ready to paste."""
        try:
            out = self._image_render(opts)
            path = None
            if sys.platform == "darwin":
                import tempfile
                path = os.path.join(tempfile.mkdtemp(), "image.png")
                out.save(path, "PNG")
            capture.copy_to_clipboard(out, path)
            return {"ok": True, "width": out.width, "height": out.height}
        except Exception as e:
            return {"error": str(e)}

    def image_reveal(self, path):
        """Show the saved file in its folder."""
        if not path or not os.path.exists(path):
            return
        if sys.platform == "win32":
            subprocess.Popen(["explorer", "/select," + os.path.normpath(path)])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", path])
        else:
            subprocess.Popen(["xdg-open", os.path.dirname(path)])

    # ---------- image tool: a whole folder ----------
    def _batch_folder_info(self, folder, subfolders=True):
        found = imagebatch.scan(folder, bool(subfolders))
        return {"path": folder, "name": os.path.basename(os.path.normpath(folder)) or folder,
                "pictures": len(found["pictures"]), "other": found["other"], "folders": found["folders"],
                "bytes": found["bytes"], "bytes_text": imagetool.human_size(found["bytes"])}

    def batch_pick(self, subfolders=True):
        """Choose the folder whose pictures will all be converted."""
        result = self._window.create_file_dialog(webview.FileDialog.FOLDER)
        if not result:
            return None
        return self.batch_folder(result[0] if isinstance(result, (list, tuple)) else result, subfolders)

    def batch_folder(self, path, subfolders=True):
        """Look inside a folder (picked, or dropped on the window): how many pictures are in it."""
        try:
            if not path or not os.path.isdir(path):
                return {"error": "That is not a folder."}
            return self._batch_folder_info(path, subfolders)
        except Exception as e:
            return {"error": "Could not look inside the folder: %s" % e}

    def batch_start(self, folder, opts):
        """Convert every picture in the folder into a NEW folder next to it."""
        try:
            fallback = os.path.join(capture.pictures_folder(), "Digimo Toolbox Images")
            info = self.batch.start(folder, opts, fallback_parent=fallback)
            return {"ok": True, **info}
        except ValueError as e:
            return {"error": str(e)}
        except Exception as e:
            return {"error": "Could not start: %s" % e}

    def batch_status(self):
        st = self.batch.status()
        if "bytes_in" in st:
            st["bytes_in_text"] = imagetool.human_size(st["bytes_in"])
            st["bytes_out_text"] = imagetool.human_size(st["bytes_out"])
            secs = int(round(st.get("elapsed", 0)))
            st["elapsed_text"] = "%d s" % secs if secs < 60 else "%d min %d s" % (secs // 60, secs % 60)
        return st

    def batch_cancel(self):
        self.batch.cancel()

    def batch_reveal(self, folder):
        """Show the new folder in Explorer / Finder."""
        if not folder or not os.path.isdir(folder):
            return
        self._open(folder)

    # ---------- PDF tool ----------
    def pdf_open(self, path):
        """Open a PDF from a file (a button, or a drop on the window)."""
        try:
            if not path or not os.path.isfile(path) or not path.lower().endswith(".pdf"):
                return {"error": "That is not a PDF."}
            pdf = pdftool.Pdf(path)
        except ValueError as e:
            return {"error": str(e)}
        except Exception:
            return {"error": "This PDF is damaged and cannot be opened."}
        old, self._pdf, self._stamps = self._pdf, pdf, {}
        if old:
            old.close()
        return {"name": os.path.basename(path), "path": path, "signed": pdf.signed,
                "bytes_text": imagetool.human_size(len(pdf.data)), "form": pdf.form,
                "pages": [{"w": w, "h": h} for w, h in pdf.sizes]}

    def pdf_open_dialog(self):
        result = self._window.create_file_dialog(webview.FileDialog.OPEN, file_types=("PDF (*.pdf)",))
        if not result:
            return None
        return self.pdf_open(result[0] if isinstance(result, (list, tuple)) else result)

    def pdf_page(self, index, width):
        """One page as a picture for the window, or None."""
        try:
            return self._pdf.draw(int(index), max(40, min(2400, int(width))))
        except Exception:
            return None

    def _pdf_stamp(self, img):
        key = "s%d" % (len(self._stamps) + 1)
        self._stamps[key] = img
        return {"id": key, "ratio": img.width / img.height, "preview": imagetool.preview(img, 800)}

    def pdf_logo(self):
        """Choose a logo, or a picture of a signature."""
        types = (lang.t("Pictures") + " (*.png;*.jpg;*.jpeg;*.webp;*.bmp;*.gif;*.tif;*.tiff)", lang.t("All files") + " (*.*)")
        result = self._window.create_file_dialog(webview.FileDialog.OPEN, file_types=types)
        if not result:
            return None
        try:
            return self._pdf_stamp(imagetool.load(result[0] if isinstance(result, (list, tuple)) else result)[0])
        except Exception:
            return {"error": "That picture cannot be opened. Try a PNG or JPG."}

    def pdf_sign(self, url, trim=True):
        """The signature that was drawn in the window (or words the PDF fonts cannot write)."""
        try:
            return self._pdf_stamp(pdftool.picture_from_url(url, trim))
        except Exception as e:
            return {"error": str(e)}

    def pdf_fields(self, index):
        """The boxes of a form on one page."""
        try:
            return self._pdf.fields(int(index))
        except Exception:
            return []

    def pdf_line(self, index, x, y):
        """The line of text that was clicked, or an error, or None when there is no text."""
        try:
            return self._pdf.line(int(index), float(x), float(y))
        except ValueError as e:
            return {"error": str(e)}
        except Exception:
            return {"error": "This text cannot be edited."}

    def pdf_take_out(self, spots):
        """The lines that are being written again: take them out of the page. Returns None or an error."""
        try:
            self._pdf.take_out([(int(p), float(x), float(y)) for p, x, y in spots])
        except Exception:
            return "This text cannot be edited."

    def pdf_sample(self):
        """Open a fresh copy of the practice form. It is a normal file in the temporary folder, so
        every button works on it."""
        path = os.path.join(tempfile.mkdtemp(prefix="digimo-"), "Sample form.pdf")
        shutil.copyfile(resource("ui", "sample-form.pdf"), path)
        return dict(self.pdf_open(path), sample=True)

    def _pdf_write(self, data):
        """Put these bytes in the file that was opened. Written next to it first and then swapped
        in, so the file is never half written. Returns None or an error."""
        pdf = self._pdf
        path = os.path.realpath(pdf.path)
        try:
            with open(path, "rb") as f:
                changed = f.read() != pdf.disk
        except FileNotFoundError:
            return "The original file was moved or deleted. Use Export to save a new file."
        if changed:
            return "Another program changed this file after you opened it. Use Export so nothing is lost."
        tmp = "%s.%s.new" % (path, uuid.uuid4().hex[:8])
        try:
            with open(tmp, "xb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            shutil.copymode(path, tmp)
            os.replace(tmp, path)
        except OSError:
            if os.path.exists(tmp):
                os.remove(tmp)
            return "The original could not be changed. It may be open in another program or protected. Use Export to save a new file."
        pdf.disk = data

    def pdf_restore(self):
        """Put the original back, as it was when it was opened. Returns None or an error."""
        return self._pdf_write(self._pdf.data) if self._pdf else "Open a PDF first."

    def _pdf_export_path(self):
        """Ask where the new PDF goes. None when the user cancels."""
        pdf = self._pdf
        folder = os.path.dirname(pdf.path)
        if folder.startswith(os.path.realpath(tempfile.gettempdir())) or folder.startswith(tempfile.gettempdir()):
            folder = os.path.expanduser("~")                  # the practice form lives in a temporary folder
        result = self._window.create_file_dialog(webview.FileDialog.SAVE, directory=folder,
                                                 save_filename=pdf.stem + "-edited.pdf", file_types=("PDF (*.pdf)",))
        path = result[0] if isinstance(result, (list, tuple)) and result else result
        return path or None

    def pdf_save(self, opts):
        """what: "save" (change the original), "export" (a new PDF, the user picks where), "extract"
        (only the given pages, next to the original) or "split" (every page its own PDF, in a new
        folder)."""
        try:
            pdf, what = self._pdf, opts.get("what")
            if pdf is None:
                return {"error": "Open a PDF first."}
            if what not in ("save", "export", "extract", "split"):
                return {"error": "Unknown way to save."}
            target = None
            if what == "export":
                target = self._pdf_export_path()
                if not target:
                    return {"cancelled": True}
                if os.path.exists(target) and os.path.samefile(target, pdf.path):
                    what = "save"                             # the original was picked: same rules as Save
            if what == "save" and pdf.signed:
                return {"error": "This PDF has a digital signature, and changing the file would remove it. Use Export to make a new file."}
            pages, level = opts.get("pages"), opts.get("level")
            items = [dict(s, image=self._stamps[s["id"]]) if s.get("kind", "image") == "image" else s
                     for s in opts.get("items") or []]
            values = {str(k): str(v) for k, v in (opts.get("values") or {}).items()}
            data = pdf.build(pages, items, level, values)
            untouched = what in ("save", "export") and not items and not values and pdf.base is pdf.data \
                and len(pages) == len(pdf.sizes)
            if untouched and len(data) >= len(pdf.data):
                data = pdf.data                               # nothing to gain: keep it exactly as it was
                if what == "save" and pdf.disk == data:
                    return {"same": True}
            folder = os.path.dirname(pdf.path)
            if what in ("extract", "split") and not os.access(folder, os.W_OK):
                folder = os.path.join(capture.pictures_folder(), "Digimo Toolbox PDF")
                os.makedirs(folder, exist_ok=True)
            count = len(pages)
            if what == "save":
                error, path = self._pdf_write(data), pdf.path
                if error:
                    return {"error": error}
            elif what == "export":
                if target.lower().endswith(".pdf"):
                    path = target                             # the system's own window asked before replacing a file
                    tmp = "%s.%s.new" % (path, uuid.uuid4().hex[:8])
                    with open(tmp, "xb") as f:
                        f.write(data)
                    os.replace(tmp, path)
                else:
                    path = imagetool.write_new(data, os.path.dirname(target), os.path.basename(target), ".pdf")
            elif what == "split":
                path, count = pdftool.split(data, folder, pdf.stem)
            else:
                path = imagetool.write_new(data, folder, pdf.stem + "-extract", ".pdf")
            return {"path": path, "name": os.path.basename(path), "count": count, "original": what == "save",
                    "before_text": imagetool.human_size(len(pdf.data)), "after_text": imagetool.human_size(len(data))}
        except Exception as e:
            return {"error": "Could not save: %s" % e}

    # ---------- saved details tab ----------
    STASH_ERROR = "Your saved details cannot be read. The file was left as it is: %s"

    def stash_load(self):
        try:
            return dict(stash.load(), starters=stash.STARTERS)
        except (OSError, ValueError):
            return {"error": self.STASH_ERROR % stash.path()}

    def stash_save(self, data):
        try:
            stash.save(data)
            return {}
        except ValueError:
            return {"error": self.STASH_ERROR % stash.path()}
        except OSError as e:
            return {"error": "Could not save: %s" % e}

    def copy_text(self, text):
        """Copy a saved detail. Returns None or an error."""
        return capture.copy_text(str(text))

    # ---------- saved links tab ----------
    def links_load(self):
        try:
            return {"links": links.load()}
        except (OSError, ValueError):
            return {"error": "Your saved links cannot be read. The file was left as it is: %s" % links.path()}

    def links_save(self, rows):
        try:
            return {"links": links.save(rows)}
        except ValueError as e:
            return {"error": str(e)}
        except OSError as e:
            return {"error": "Could not save: %s" % e}

    def link_open(self, url):
        """Open a link in the browser. Returns None or an error."""
        try:
            webbrowser.open(links.address(url))
        except ValueError as e:
            return str(e)

    # ---------- Digimo Mail account and team chat ----------
    _sign_in = None

    def account_state(self):
        """Who is signed in, or None. The token goes to the chat page only (see ui/app.js)."""
        d = account.saved()
        return d and {"name": d.get("name") or "", "token": d["token"], "server": account.SERVER}

    def account_sign_in(self):
        """Ask for a code and open the browser. {"code", "error"}"""
        try:
            self._sign_in = account.SignIn()
            self._sign_in.open_browser()
            return {"code": self._sign_in.code, "error": None}
        except account.Refused as e:
            return {"code": None, "error": str(e)}
        except (OSError, KeyError, ValueError, TypeError):
            return {"code": None, "error": account.NO_ANSWER}

    def account_open_browser(self):
        if self._sign_in:
            self._sign_in.open_browser()

    def account_check(self):
        """Has the person said yes? {"state": waiting, connected, denied, gone or error, "error"}"""
        if not self._sign_in:
            return {"state": "gone", "error": None}
        try:
            state = self._sign_in.check()
        except account.Refused as e:
            state, error = ("waiting", None) if e.code in (429, 502, 503) else ("error", str(e))
            if state == "error":
                self._sign_in = None
            return {"state": state, "error": error}
        except OSError:
            return {"state": "waiting", "error": None}       # a short break in the internet: ask again
        if state != "waiting":
            self._sign_in = None
        return {"state": state, "error": None}

    def account_cancel(self):
        self._sign_in = None

    def account_sign_out(self):
        """False when Digimo Mail did not hear it (the sign-in is gone from this computer either way)."""
        return account.sign_out()

    # ---------- media library tab ----------
    def media_list(self):
        try:
            return {"folder": media.folder(), "items": media.items()}
        except OSError as e:
            return {"error": "Your media folder cannot be read: %s" % (e.strerror or e)}

    def media_add(self, paths):
        """Copy files, or the media inside folders, into the library."""
        try:
            return media.add([str(p) for p in paths])
        except OSError as e:
            return {"error": "Could not add: %s" % (e.strerror or e)}

    def media_add_dialog(self):
        types = (lang.t("Media") + " (%s)" % ";".join("*" + x for exts in media.KINDS.values() for x in exts), lang.t("All files") + " (*.*)")
        picked = self._window.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=True, file_types=types)
        return list(picked) if picked else None

    def media_thumb(self, path):
        """A small picture for the gallery, or None when this kind of file cannot be drawn."""
        try:
            return capture.thumbnail(path)
        except Exception:
            return None

    def media_open_folder(self):
        os.makedirs(media.folder(), exist_ok=True)
        self._open(media.folder())

    # ---------- Pulse: the computer, its drives, cleaning ----------
    def pulse_computer(self):
        got = pulse.computer()
        self._pulse_links = dict(got["links"])
        return dict(got, links=list(self._pulse_links))

    def pulse_link(self, name):
        address = self._pulse_links.get(name)
        if address and address.startswith("https://"):
            webbrowser.open(address)
        elif address and sys.platform == "win32":
            os.startfile(address)
        elif address:
            subprocess.Popen(["open", address])

    def pulse_drives(self):
        return pulse.drives()

    def pulse_speed(self, path):
        if self.queue.busy():
            return {"error": "Wait until the copying is finished. It would change the result."}
        try:
            return pulse.speed(path)
        except (OSError, ValueError, TypeError) as e:
            return {"error": str(e) if isinstance(e, ValueError) else "Could not test this drive: %s" % (getattr(e, "strerror", None) or e)}

    def pulse_scan(self):
        self._cleaner.start()

    def pulse_twins(self):
        picked = self._dialog(webview.FileDialog.FOLDER)
        if picked and not pulse.has_bin(picked["path"]):
            return {"error": "This drive has no Recycle Bin, so files there cannot be cleaned up safely."}
        if picked:
            self._cleaner.start(picked["path"])
        return picked

    def pulse_status(self):
        return self._cleaner.status()

    def pulse_stop(self):
        self._cleaner.stop()

    def pulse_clean(self, names):
        return self._cleaner.clean_junk(names)

    def pulse_clean_twins(self, paths):
        return self._cleaner.clean_twins(paths)

    def language(self, computer="en"):
        """The language to show: the one chosen, or the one of the computer the first time."""
        chosen = settings.load()["language"] or ("pt" if str(computer).lower().startswith("pt") else "en")
        return self._use_language(chosen)

    def set_language(self, code):
        code = self._use_language(code)
        settings.save({"language": code})
        return code

    def _use_language(self, code):
        code = lang.use(code)
        if self._tray:
            self._tray.relabel()
        return code

    def set_capture_notes(self, on):
        settings.save({"capture_notes": bool(on)})
        return bool(on)

    def set_capture_clipboard(self, on):
        settings.save({"capture_clipboard": bool(on)})
        return bool(on)

    def set_startup(self, on):
        """The "Start with Windows" / "Start with your Mac" switch."""
        on = bool(on)
        if sys.platform == "darwin":
            tray_mac.start_at_login(on)
            return on
        settings.save({"start_with_windows": on})
        try:
            tray.start_with_windows(os.path.abspath(__file__), on)
        except OSError:
            pass
        return on

    def show_tool(self, tool):
        """The menu bar or tray menu: go to one tool."""
        self._window.evaluate_js("window.bmOpenTool && window.bmOpenTool(%s)" % json.dumps(tool))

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
        for name in ("index.html", "style.css", "app.js", "lang.js", "pt.js"):
            assert os.path.isfile(resource("ui", name)), "missing ui/" + name
        for name in ("app-icon.ico", "tray-icon.ico"):
            assert os.path.isfile(resource("brand", name)), "missing brand/" + name
        with tempfile.TemporaryDirectory() as t:
            from PIL import Image                      # proves Pillow is packed into the app
            shot = capture.save(Image.new("RGB", (40, 30), (0, 198, 165)), os.path.join(t, "shots"))
            with Image.open(shot) as back:
                assert back.size == (40, 30), "capture picture was not saved right"
            if sys.platform == "win32":
                import area_win                        # proves the select-area screen is packed in
                assert area_win.box_from_points(9, 8, 2, 1) == (2, 1, 9, 8)
                import picker_win                      # proves the color pick screen is packed in
                assert callable(picker_win.pick_color_own_thread)
            if sys.platform == "darwin":
                assert callable(tray_mac.Tray)          # proves the menu bar icon is packed in
            store = account.keyring.get_keyring()      # proves the system's safe place for the sign-in is packed in
            assert store.priority >= 1, "no safe place for the sign-in: " + repr(store)
            assert os.path.isfile(account.certifi.where()), "missing the list for secure connections"
            assert pulse.drives() and pulse.computer()["groups"], "Pulse cannot read this computer"
            assert lang.words()["Save"] == "Guardar", "the Portuguese list is not packed"
            import annotate                            # proves the note shapes, colors and Image tool are packed in
            assert annotate.norm_rect((9, 8), (2, 1)) == (2, 1, 9, 8)
            assert colors.parse("#00c6a5") is not None, "color parsing broke"
            pic = Image.new("RGB", (80, 40), (0, 198, 165))
            out = imagetool.render(pic, crop=(0, 0, 40, 40), resize={"mode": "percent", "percent": 50})
            assert out.size == (20, 20), "image tool resize broke"
            for kind in ("png", "jpg", "webp"):
                assert len(imagetool.encode(out, kind, 80)) > 0, "image tool cannot write " + kind
            import imagebatch                          # folder convert: one picture in, one new folder out
            pics = os.path.join(t, "pics")
            os.makedirs(pics)
            pic.save(os.path.join(pics, "one.png"))
            runner = imagebatch.Batch()
            made = runner.start(pics, {"format": "webp", "size": {"mode": "fit", "w": 40, "h": 40}})
            runner.wait(30)
            assert runner.status()["ok"] == 1, "folder convert failed"
            with Image.open(os.path.join(made["out_folder"], "one.webp")) as back:
                assert back.size == (40, 20), "folder convert did not keep the ratio"
            sheet = os.path.join(t, "sheet.pdf")       # PDF tool: draw, stamp, compress, save
            pic.save(sheet, "PDF")
            pdf = pdftool.Pdf(sheet)
            assert pdf.draw(0, 60).startswith("data:image/jpeg"), "PDF page was not drawn"
            made = pdf.build(items=[{"image": pic, "page": None, "x": 0, "y": 0, "w": .5},
                                    {"kind": "text", "x": 0, "y": .5, "size": 9, "color": "#000000", "text": "Hi"}], level="strong")
            pdf.close()
            assert made.startswith(b"%PDF"), "PDF was not written"
            assert media.add([shot], os.path.join(t, "media"))["added"] == 1, "media library cannot add a file"
            assert "capture_folder" in settings.DEFAULTS, "settings are not packed"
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
            import time                                # the copy queue: two jobs, one after the other
            q = jobqueue.JobQueue(lambda it: engine.Job(it["src"], it["dst"], it["mode"], it["clash"]))
            for n in ("c1", "c2"):
                os.makedirs(os.path.join(t, n))
                q.add({"src": os.path.join(t, "a", "Box (2)"), "dst": os.path.join(t, n), "mode": "copy", "clash": "keep"})
            end = time.time() + 30
            while q.busy() and time.time() < end:
                time.sleep(0.05)
            assert not q.busy(), "the copy queue did not finish"
            for n in ("c1", "c2"):
                assert os.path.isfile(os.path.join(t, n, "Box (2)", "sub", "two.bin")), "queued copy " + n + " missing"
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
    if "--capture" in sys.argv or "--capture-area" in sys.argv:
        # full screen, or drag a box first: save to the capture folder and copy
        r = Api()._capture("area" if "--capture-area" in sys.argv else "full", show_after=False)
        if r.get("cancelled"):
            print("Cancelled")
            sys.exit(2)
        print(r["path"] if not r["error"] else r["error"] + "  " + str(r["path"]))
        sys.exit(0 if r["copied"] else 1)
    title = "Digimo Toolbox " + VERSION
    if tray.already_running(title):          # one copy only: show the open one instead
        return
    tray.set_app_id()
    if tray.supported() and "--no-startup" not in sys.argv:
        try:
            # start quietly in the tray at every sign-in, unless switched off in the app
            tray.start_with_windows(__file__, settings.load()["start_with_windows"])
        except OSError:
            pass
    api = Api()
    on_mac = sys.platform == "darwin"
    if on_mac:
        tray_mac.only_own_page_may_call()
    in_tray = (tray.supported() or on_mac) and "--tray" in sys.argv     # started at sign-in: no window yet
    # On Windows the window always starts hidden: the tray code gives the taskbar the
    # Digimo logo first, then shows the window (unless started quietly at sign-in).
    api._window = webview.create_window(
        title, resource("ui", "index.html"), js_api=api, hidden=tray.supported() or in_tray,
        width=780, height=560, min_size=(400, 440), background_color="#0d1015")
    api._window.events.loaded += api.watch_drops
    icon = resource("brand", "app-icon.ico")
    if tray.supported():
        app_tray = tray.Tray(api._window, resource("brand", "tray-icon.ico"), window_icon_path=icon,
                             show_window=not in_tray, on_capture=api.capture_from_tray,
                             on_folder=api.capture_open_folder, on_color=api.color_from_tray,
                             on_tool=api.show_tool)
        api._tray = app_tray
        api._window.events.shown += app_tray.start
        api._window.events.closed += app_tray.remove
    elif on_mac:
        api._tray = tray_mac.Tray(api._window, resource("brand", "tray-icon.ico"), on_capture=api.capture_from_tray,
                                  on_folder=api.capture_open_folder, on_color=api.color_from_tray,
                             on_tool=api.show_tool)
        api._window.events.shown += api._tray.start
    webview.start(debug="--debug" in sys.argv, icon=icon if tray.supported() else None)


if __name__ == "__main__":
    main()
