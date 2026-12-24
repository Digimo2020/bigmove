"""Digimo Toolbox icon in the Mac menu bar (top right, next to the clock).

Mac only; the Windows tray is in tray.py and offers the same menu. Uses AppKit, which
pywebview already loads, so nothing extra has to be installed.

Also here: closing the window only hides it, start at login (a LaunchAgent of the current
user, off until switched on in the app), the system color picker, and the screen permission.
"""
import os
import plistlib
import sys
import threading
import time
import webbrowser

import AppKit
import Foundation
import objc
import Quartz
from PyObjCTools import AppHelper

import lang
import tools

ICON_HEIGHT = 18                 # points; the usual size in the menu bar
AGENT_ID = "com.digimo.toolbox.login"


# ---------- start at login ----------
def app_bundle():
    """The .app this program runs from, or None when run from source."""
    if not getattr(sys, "frozen", False):
        return None
    top = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(sys.executable))))
    return top if top.endswith(".app") else None


def agent_path():
    return os.path.expanduser("~/Library/LaunchAgents/%s.plist" % AGENT_ID)


def starts_at_login():
    """True / False, or None when it cannot be offered (run from source)."""
    return os.path.isfile(agent_path()) if app_bundle() else None


def start_at_login(on):
    """Open the app quietly at every sign-in, or stop doing so. No admin needed."""
    bundle, file = app_bundle(), agent_path()
    if on and bundle:
        os.makedirs(os.path.dirname(file), exist_ok=True)
        with open(file, "wb") as f:
            plistlib.dump({"Label": AGENT_ID, "RunAtLoad": True,
                           "ProgramArguments": ["/usr/bin/open", "-a", bundle, "--args", "--tray"]}, f)
    elif not on and os.path.isfile(file):
        os.remove(file)


# ---------- screen ----------
def screen_allowed():
    """False when macOS does not let the app see the screen (pictures would show only the
    wallpaper). The first time, macOS then shows its own question."""
    if Quartz.CGPreflightScreenCaptureAccess():
        return True
    AppHelper.callAfter(Quartz.CGRequestScreenCaptureAccess)
    return False


def pick_color():
    """The system's own magnifier. Returns (r, g, b), or None when cancelled.
    Call from a worker thread: it waits for the user."""
    done, result = threading.Event(), []

    def picked(color):
        try:
            c = color and color.colorUsingColorSpace_(AppKit.NSColorSpace.sRGBColorSpace())
            if c:
                result.append(tuple(max(0, min(255, int(round(v * 255)))) for v in
                                    (c.redComponent(), c.greenComponent(), c.blueComponent())))
        finally:
            done.set()

    def show():
        keep.append(AppKit.NSColorSampler.alloc().init())
        keep[0].showSamplerWithSelectionHandler_(picked)

    keep = []                    # the sampler must stay alive until the user has clicked
    AppHelper.callAfter(show)
    done.wait()
    return result[0] if result else None


# ---------- the icon ----------
class _MenuTarget(AppKit.NSObject):
    """Receives the menu clicks and hands them to plain Python functions."""

    def run_(self, sender):
        self.actions[sender.tag()]()


class Tray:
    def __init__(self, window, icon_path, title="Digimo Toolbox", on_capture=None, on_folder=None, on_color=None,
                 on_tool=None):
        self.window = window
        self.icon_path = icon_path
        self.title = title
        self.on_capture = on_capture        # on_capture(kind, window_was_open), kind = "full"/"area"
        self.on_folder = on_folder
        self.on_color = on_color            # on_color(window_was_open)
        self.on_tool = on_tool              # on_tool(id): show that tool in the window
        self.item = None
        self.last_item = None
        self.last_path = None
        self.quitting = False
        self.awake = None
        self._install_app_hooks()
        window.events.closing += self._on_closing

    def _install_app_hooks(self):
        """Dock click brings the hidden window back; Quit (Cmd+Q, sign-out) really quits."""
        from webview.platforms.cocoa import BrowserView
        tray = self

        def applicationShouldHandleReopen_hasVisibleWindows_(self, app, visible):
            tray.open_window()
            return True

        def applicationShouldTerminate_(self, app):
            tray.quitting = True
            return AppKit.NSTerminateNow

        objc.classAddMethods(BrowserView.AppDelegate, [
            objc.selector(applicationShouldHandleReopen_hasVisibleWindows_,
                          selector=b"applicationShouldHandleReopen:hasVisibleWindows:", signature=b"Z@:@Z"),
            objc.selector(applicationShouldTerminate_,
                          selector=b"applicationShouldTerminate:", signature=b"I@:@")])

    def start(self):
        """Call once the window is ready. Safe from any thread."""
        AppHelper.callAfter(self._create)

    def _create(self):
        if self.item is not None:
            return
        image = AppKit.NSImage.alloc().initWithContentsOfFile_(self.icon_path)
        size = image.size()
        image.setSize_((ICON_HEIGHT * size.width / size.height, ICON_HEIGHT))
        image.setTemplate_(True)            # macOS makes it white or black to suit the bar
        image.setAccessibilityDescription_(self.title)

        self.target = _MenuTarget.alloc().init()
        self.target.actions = []
        self.labels = []                    # menu entry, its English text, its English hint
        menu = AppKit.NSMenu.alloc().init()
        menu.setAutoenablesItems_(False)

        def item(text, action, symbol, tip=None):
            it = AppKit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(text, b"run:", "")
            it.setTarget_(self.target)
            it.setTag_(len(self.target.actions))
            self.target.actions.append(action)
            it.setImage_(AppKit.NSImage.imageWithSystemSymbolName_accessibilityDescription_(symbol, None))
            self.labels.append((it, text, tip))
            menu.addItem_(it)
            return it

        def line():
            menu.addItem_(AppKit.NSMenuItem.separatorItem())

        def heading(text):
            if hasattr(AppKit.NSMenuItem, "sectionHeaderWithTitle_"):        # macOS 14 and later
                it = AppKit.NSMenuItem.sectionHeaderWithTitle_(text)
            else:
                it = AppKit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(text, None, "")
                it.setEnabled_(False)
            self.labels.append((it, text, None))
            menu.addItem_(it)

        item("Full screen", lambda: self.capture("full"), "display")
        item("Select area", lambda: self.capture("area"), "crop")
        item("Pick color", self.pick_color, "eyedropper")
        line()
        self.last_item = item("Last picture", self._open_last, "clock")
        self.last_item.setEnabled_(False)
        item("Capture folder", self.on_folder, "folder")
        line()
        heading("Apps")
        for id_, name, what, symbol, _ in tools.TOOLS:
            item(name, lambda id_=id_: self.open_tool(id_), symbol, what)
        line()
        heading(tools.MAKER)
        for name, address, symbol, _ in tools.LINKS:
            item(name, lambda address=address: webbrowser.open(address), symbol, address)
        line()
        item(self.title, self.open_window, "macwindow")
        item("Quit", self.quit, "power")
        self._relabel()

        bar = AppKit.NSStatusBar.systemStatusBar()
        self.item = bar.statusItemWithLength_(AppKit.NSVariableStatusItemLength)
        self.item.button().setImage_(image)
        self.item.button().setImagePosition_(AppKit.NSImageLeft)
        self.item.button().setToolTip_(self.title)
        self.item.setMenu_(menu)
        # Without this, macOS may slow a copy down while the window is hidden.
        self.awake = Foundation.NSProcessInfo.processInfo().beginActivityWithOptions_reason_(
            Foundation.NSActivityUserInitiatedAllowingIdleSystemSleep, "Copies run while the window is hidden")

    def relabel(self):
        """The language was changed. Safe from any thread."""
        AppHelper.callAfter(self._relabel)

    def _relabel(self):
        for it, text, tip in getattr(self, "labels", ()):
            it.setTitle_(lang.t(text))
            it.setToolTip_(lang.t(tip))

    # -- window --
    def _on_closing(self):
        """The red button only hides the window: the app stays in the menu bar."""
        if self.quitting:
            return True
        self.window.hide()
        return False

    def _visible(self):
        return bool(self.window.native.isVisible())

    def open_window(self):
        if self.window.native.isMiniaturized():
            self.window.native.deminiaturize_(None)
        self.window.show()

    def open_tool(self, tool):
        self.open_window()
        # on a worker thread: the window answers on this one, so waiting here would freeze both
        threading.Thread(target=self.on_tool, args=(tool,), daemon=True).start()

    def quit(self):
        AppKit.NSApplication.sharedApplication().terminate_(None)

    # -- tools --
    def capture(self, kind):
        """The picture is taken on a worker thread, so the menu and window stay live."""
        was_open = self._visible()

        def work():
            time.sleep(0.3)                  # let the menu fade out of the picture
            self.on_capture(kind, was_open)
        threading.Thread(target=work, daemon=True).start()

    def pick_color(self):
        threading.Thread(target=self.on_color, args=(self._visible(),), daemon=True).start()

    # -- feedback --
    def notify(self, title, text, path=None, error=False):
        """Success: a short tick next to the icon. A problem: a message that explains it.
        Safe from any thread."""
        AppHelper.callAfter(self._show_note, title, text, path, error)

    def _show_note(self, title, text, path, error):
        if self.item is None:
            return
        if path:
            self.last_path = path
            self.last_item.setEnabled_(True)
        if not error:
            self.item.button().setTitle_(" \u2713")
            self.item.button().setToolTip_(title)
            threading.Timer(2.5, AppHelper.callAfter, (self._clear_note,)).start()
            return
        AppKit.NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
        alert = AppKit.NSAlert.alloc().init()
        alert.setMessageText_(title)
        alert.setInformativeText_(text)
        alert.runModal()

    def _clear_note(self):
        self.item.button().setTitle_("")
        self.item.button().setToolTip_(self.title)

    def _open_last(self):
        if self.last_path and os.path.exists(self.last_path):
            AppKit.NSWorkspace.sharedWorkspace().openURL_(Foundation.NSURL.fileURLWithPath_(self.last_path))


def only_own_page_may_call():
    """The chat is a page of Digimo Mail in a frame. pywebview on a Mac listens to every frame of the window, so without
    this that page could call the app's own functions (copy, move, open files). Only the app's own page may."""
    from webview.platforms import cocoa
    bridge = cocoa.BrowserView.JSBridge
    original = bridge.userContentController_didReceiveScriptMessage_

    def userContentController_didReceiveScriptMessage_(self, controller, message):
        if message.frameInfo().isMainFrame():
            original(self, controller, message)

    objc.classAddMethods(bridge, [userContentController_didReceiveScriptMessage_])
