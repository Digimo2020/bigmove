"""Digimo Toolbox icon in the Windows tray (the icons next to the clock).

Windows only. Uses the WinForms NotifyIcon that pywebview already loads, so nothing
extra has to be installed. It sets no hotkeys and never touches the clipboard.

Also here: closing the window only hides it to the tray, the app starts with Windows
(current user's Run list), and only one copy runs at a time.
"""
import sys
import webbrowser

import lang
import tools


def supported():
    return sys.platform == "win32"


# The taskbar name of the app. Windows remembers a logo per name: the first name,
# "Digimo.Toolbox", got stuck with Python's logo on this PC, so this one is new.
APP_ID = "Digimo.Toolbox.App"


def set_app_id(app_id=None):
    """Give the app its own taskbar button and icon, instead of Python's."""
    app_id = app_id or APP_ID
    if not supported():
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
    except Exception:
        pass


def set_window_taskbar_icon(hwnd, icon_path, app_id=None, name="Digimo Toolbox"):
    """Tell the taskbar which logo to show for this window. Without it, Windows can show
    Python's logo, because the program that runs is pythonw.exe. Set it while the window
    is hidden: the taskbar reads it when the window appears."""
    if not supported():
        return False
    app_id = app_id or APP_ID
    import ctypes
    from ctypes import POINTER, byref, c_ulong, c_ushort, c_void_p, c_wchar_p, wintypes

    class GUID(ctypes.Structure):
        _fields_ = [("a", c_ulong), ("b", c_ushort), ("c", c_ushort), ("d", ctypes.c_ubyte * 8)]

    def guid(s):
        import uuid
        u = uuid.UUID(s)
        g = GUID(u.fields[0], u.fields[1], u.fields[2])
        g.d[:] = u.bytes[8:]
        return g

    class PROPERTYKEY(ctypes.Structure):
        _fields_ = [("fmtid", GUID), ("pid", c_ulong)]

    class PROPVARIANT(ctypes.Structure):
        _fields_ = [("vt", c_ushort), ("r1", c_ushort), ("r2", c_ushort), ("r3", c_ushort),
                    ("val", c_void_p), ("pad", c_void_p)]

    fmt = "{9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3}"            # the AppUserModel properties
    store = c_void_p()
    get = ctypes.windll.shell32.SHGetPropertyStoreForWindow
    get.argtypes = [wintypes.HWND, POINTER(GUID), POINTER(c_void_p)]
    if get(hwnd, byref(guid("{886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99}")), byref(store)) != 0:
        return False
    vtbl = ctypes.cast(ctypes.cast(store, POINTER(c_void_p))[0], POINTER(c_void_p))
    SetValue = ctypes.WINFUNCTYPE(ctypes.HRESULT, c_void_p, POINTER(PROPERTYKEY), POINTER(PROPVARIANT))(vtbl[6])
    Commit = ctypes.WINFUNCTYPE(ctypes.HRESULT, c_void_p)(vtbl[7])
    Release = ctypes.WINFUNCTYPE(c_ulong, c_void_p)(vtbl[2])
    keep = []
    try:
        cmd = subprocess_line()
        for pid, text in ((5, app_id), (3, icon_path), (4, name), (2, cmd)):
            s = c_wchar_p(text)
            keep.append(s)
            pv = PROPVARIANT(31, 0, 0, 0, ctypes.cast(s, c_void_p), None)     # VT_LPWSTR
            SetValue(store, byref(PROPERTYKEY(guid(fmt), pid)), byref(pv))
        Commit(store)
        return True
    except OSError:
        return False
    finally:
        Release(store)


def subprocess_line():
    """The command that starts the app again (used if the taskbar button is pinned)."""
    import os
    import sys
    if getattr(sys, "frozen", False):
        return '"%s"' % sys.executable
    main = os.path.abspath(sys.argv[0])
    return '"%s" "%s"' % (sys.executable.replace("python.exe", "pythonw.exe"), main)


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "Digimo Toolbox"


def startup_command(script):
    """How Windows should start the app at sign-in: quietly, in the tray."""
    if getattr(sys, "frozen", False):
        return '"%s" --tray' % sys.executable
    import os
    exe = sys.executable
    pythonw = os.path.join(os.path.dirname(exe), "pythonw.exe")
    if os.path.isfile(pythonw):
        exe = pythonw                          # no black console window at sign-in
    return '"%s" "%s" --tray' % (exe, os.path.abspath(script))


def start_with_windows(script, on=True):
    """Add (or remove) the app in the current user's sign-in programs. No admin needed."""
    if not supported():
        return False
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if on:
            winreg.SetValueEx(key, RUN_NAME, 0, winreg.REG_SZ, startup_command(script))
        else:
            try:
                winreg.DeleteValue(key, RUN_NAME)
            except FileNotFoundError:
                pass
    return True


def starts_with_windows():
    if not supported():
        return None
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            return winreg.QueryValueEx(key, RUN_NAME)[0]
    except FileNotFoundError:
        return None


_mutex = None


def already_running(title):
    """True if Digimo Toolbox is already open; then its window is brought to the front,
    so starting it twice never makes two tray icons."""
    global _mutex
    if not supported():
        return False
    import ctypes
    k32, u32 = ctypes.windll.kernel32, ctypes.windll.user32
    k32.CreateMutexW.restype = ctypes.c_void_p
    _mutex = k32.CreateMutexW(None, False, "Local\\DigimoToolbox.SingleCopy")
    if k32.GetLastError() != 183:              # ERROR_ALREADY_EXISTS
        return False
    u32.FindWindowW.restype = ctypes.c_void_p
    h = u32.FindWindowW(None, title)
    if h:
        u32.ShowWindow(ctypes.c_void_p(h), 9)                   # SW_RESTORE: show it, un-minimised
        u32.SetForegroundWindow(ctypes.c_void_p(h))
    return True


def symbol_image(char, size=32):
    """A small menu icon, drawn from the symbol font that comes with Windows 10 and 11.
    None when that font is missing: the menu then simply has no icons."""
    from System.Drawing import (Bitmap, Color, Font, FontStyle, Graphics, GraphicsUnit,
                                RectangleF, SolidBrush, StringAlignment, StringFormat)
    from System.Drawing.Text import TextRenderingHint
    font = Font("Segoe MDL2 Assets", float(size * 0.8), FontStyle.Regular, GraphicsUnit.Pixel)
    if font.Name != "Segoe MDL2 Assets":
        return None
    bmp = Bitmap(size, size)
    g = Graphics.FromImage(bmp)
    g.TextRenderingHint = TextRenderingHint.AntiAlias
    middle = StringFormat()
    middle.Alignment = middle.LineAlignment = StringAlignment.Center
    ink = SolidBrush(Color.FromArgb(255, 60, 66, 76))
    g.DrawString(char, font, ink, RectangleF(0.0, 0.0, float(size), float(size)), middle)
    for o in (ink, middle, g, font):
        o.Dispose()
    return bmp


class Tray:
    """Double-click the icon: picture of the whole screen (saved and copied).
    Right-click: menu with the screen tools, the capture folder, every app, open, quit."""

    def __init__(self, window, icon_path, title="Digimo Toolbox", window_icon_path=None,
                 show_window=False, on_capture=None, on_folder=None, on_color=None, on_tool=None):
        self.window = window
        self.on_capture = on_capture        # on_capture(kind, window_was_open), kind = "full"/"area"
        self.on_folder = on_folder
        self.on_color = on_color            # on_color(window_was_open)
        self.on_tool = on_tool              # on_tool(id): show that tool in the window
        self.last_path = None
        self.show_window = show_window      # the window starts hidden; show it once ready
        self.icon_path = icon_path
        self.window_icon_path = window_icon_path
        self.title = title
        self.icon = None
        self.labels = []                    # menu entry, its English text, its English hint
        self.quitting = False
        self.was_visible = None
        self.watch = None

    def start(self):
        """Call once the window is shown. The icon is made on the window's own thread.

        BeginInvoke, not Invoke: the window waits for this event handler to finish,
        so waiting here for the window would freeze both."""
        if not supported() or self.icon is not None:
            return
        from System import Action
        form = self.window.native
        form.BeginInvoke(Action(self._create))

    def _create(self):
        from System.Drawing import Icon
        from System.Windows.Forms import (ContextMenuStrip, NotifyIcon, SystemInformation,
                                          ToolStripLabel, ToolStripMenuItem, ToolStripSeparator)

        ni = NotifyIcon()
        ni.Icon = Icon(self.icon_path, SystemInformation.SmallIconSize)   # 16, 20 or 24 px by display scale
        ni.DoubleClick += lambda s, e: self.capture("full")
        ni.BalloonTipClicked += lambda s, e: self._open_last()

        from System.Drawing import Font, FontStyle
        menu = ContextMenuStrip()

        def item(text, action, symbol, bold=False, tip=None):
            it = ToolStripMenuItem(text)
            it.Image = symbol_image(symbol)
            self.labels.append((it, text, tip))
            it.Click += lambda s, e: action()
            if bold:
                it.Font = Font(it.Font, FontStyle.Bold)    # the double-click action
            menu.Items.Add(it)
            return it

        if self.on_capture:
            item("Full screen", lambda: self.capture("full"), "\uE740", bold=True)
            item("Select area", lambda: self.capture("area"), "\uE7A8")
            if self.on_color:
                item("Pick color", self.pick_color, "\uEF3C")
        if self.on_folder:
            item("Capture folder", self.on_folder, "\uE8B7")
        if self.on_capture or self.on_folder:
            menu.Items.Add(ToolStripSeparator())
        def heading(text):
            it = ToolStripLabel(text)
            it.Enabled = False
            self.labels.append((it, text, None))
            menu.Items.Add(it)

        if self.on_tool:
            heading("Apps")
            for id_, name, what, _, symbol in tools.TOOLS:
                item(name, lambda id_=id_: self.open_tool(id_), symbol, tip=what)
            menu.Items.Add(ToolStripSeparator())
        heading(tools.MAKER)
        for name, address, _, symbol in tools.LINKS:
            item(name, lambda address=address: webbrowser.open(address), symbol, tip=address)
        menu.Items.Add(ToolStripSeparator())
        item(self.title, self.open_window, "\uE80F")
        item("Quit", self.quit, "\uE7E8")
        ni.ContextMenuStrip = menu

        ni.Visible = True
        self.icon = ni
        self._relabel()
        self.window.native.FormClosing += self._on_closing

        # Each time the window comes back, give Windows the Digimo icon again. Without this,
        # a window that started hidden (at sign-in) can show Python's icon on the taskbar.
        from System.Windows.Forms import Timer
        self.watch = Timer()
        self.watch.Interval = 500
        self.watch.Tick += lambda s, e: self._check_shown()
        self.watch.Start()

        form = self.window.native
        if self.window_icon_path:
            set_window_taskbar_icon(int(form.Handle.ToInt64()), self.window_icon_path)
        if self.show_window:
            self.open_window()

    def relabel(self):
        """The language was changed. Handed to the window's own thread, without waiting for it."""
        if self.icon is not None:
            from System import Action
            self.window.native.BeginInvoke(Action(self._relabel))

    def _relabel(self):
        self.icon.Text = lang.t(self.title + " - double-click for a screen picture")[:63]     # Windows allows 63 letters
        for it, text, tip in self.labels:
            it.Text = lang.t(text)
            it.ToolTipText = lang.t(tip)

    def open_tool(self, tool):
        import threading
        self.open_window()
        # on a worker thread: the window answers on this one, so waiting here would freeze both
        threading.Thread(target=self.on_tool, args=(tool,), daemon=True).start()

    def _check_shown(self):
        import ctypes
        form = self.window.native
        visible = bool(ctypes.windll.user32.IsWindowVisible(ctypes.c_void_p(int(form.Handle.ToInt64()))))
        if visible and not self.was_visible:
            if not form.Visible:
                form.Show()                 # shown from outside (a second start): keep WinForms in step
            self._refresh_window_icon()
        self.was_visible = visible

    def _refresh_window_icon(self):
        if not self.window_icon_path:
            return
        from System.Drawing import Icon
        form = self.window.native
        old = form.Icon
        form.Icon = Icon(self.window_icon_path)     # sends the icon to Windows again
        if old is not None:
            try:
                old.Dispose()
            except Exception:
                pass

    def _on_closing(self, sender, args):
        """The window's close button only hides it: the app keeps running in the tray.
        Quit in the tray menu, Windows shutting down or sign-out still close it for real."""
        from System.Windows.Forms import CloseReason
        if not self.quitting and args.CloseReason == CloseReason.UserClosing:
            args.Cancel = True
            sender.Hide()

    def capture(self, kind):
        """Runs on the window thread (tray click), so the capture itself is handed to a
        worker thread: the tray and window stay live while the picture is taken."""
        if not self.on_capture:
            self.open_window()
            return
        import threading
        was_open = bool(self.window.native.Visible)
        threading.Thread(target=self.on_capture, args=(kind, was_open), daemon=True).start()

    def pick_color(self):
        import threading
        was_open = bool(self.window.native.Visible)
        threading.Thread(target=self.on_color, args=(was_open,), daemon=True).start()

    def notify(self, title, text, path=None, error=False):
        """A small note from the tray icon. Clicking it opens the picture. Safe from any thread."""
        if self.icon is None:
            return
        from System import Action
        from System.Windows.Forms import ToolTipIcon

        def show():
            if self.icon is not None:
                self.last_path = path
                self.icon.ShowBalloonTip(3000, title, text, ToolTipIcon.Warning if error else ToolTipIcon.Info)
        try:
            self.window.native.BeginInvoke(Action(show))
        except Exception:
            pass

    def _open_last(self):
        import os
        if self.last_path and os.path.exists(self.last_path):
            os.startfile(self.last_path)

    def open_window(self):
        from System.Windows.Forms import FormWindowState
        form = self.window.native
        if form.WindowState == FormWindowState.Minimized:
            form.WindowState = FormWindowState.Normal
        form.Show()
        form.Activate()

    def quit(self):
        self.quitting = True
        self.remove()
        self.window.destroy()

    def remove(self):
        """Take the icon away, so no dead icon is left next to the clock."""
        if self.watch is not None:
            try:
                self.watch.Stop()
            except Exception:
                pass
        ni, self.icon = self.icon, None
        if ni is not None:
            try:
                ni.Visible = False
                ni.Dispose()
            except Exception:
                pass
