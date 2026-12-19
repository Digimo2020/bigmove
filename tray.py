"""BigMove in the system tray (Windows): an icon that shows progress, the time left
when you point at it, and a small menu. Closing the window during a transfer hides
it here, and the transfer keeps going.

The Mac has no tray here: its tray library must own the main thread, which the
window already uses.
"""
import sys
import threading
import time

AVAILABLE = sys.platform == "win32"

TEAL, DARK, ORANGE, RED = (47, 211, 188), (13, 16, 21), (240, 163, 58), (255, 107, 87)
BUSY = ("checking", "running", "waiting", "cleaning")


def duration(s):
    """3 s, 4 min 20 s, 1 h 5 min (the same words as the window)."""
    if s is None:
        return None
    s = max(0, int(round(s)))
    if s < 60:
        return f"{s} s"
    m, r = divmod(s, 60)
    if m < 60:
        return f"{m} min" + (f" {r} s" if r else "")
    return f"{m // 60} h {m % 60} min"


def plural(n, word):
    return f"{n} {word}" + ("" if n == 1 else "s")


def describe(s):
    """One line for the tray tooltip (Windows allows 127 characters)."""
    if not s:
        return "BigMove"
    verb = "Moving" if s.get("mode") == "move" else "Copying"
    state = s.get("state")
    q = len(s.get("questions") or [])
    if state == "checking":
        text = "Getting ready"
    elif state == "done":
        text = "All moved" if s.get("mode") == "move" else "All copied"
    elif state == "cancelled":
        text = "Stopped"
    elif state == "failed":
        text = "Finished with problems"
    else:
        total = s.get("total_bytes") or 0
        pct = int(s["done_bytes"] / total * 100) if total else 0
        if state == "cleaning":
            text = "Removing originals"
        else:
            left = s.get("left")
            if state == "waiting" or (left == 0 and q):
                when = "waiting for you"
            elif left is None:
                when = "estimating time left"
            else:
                when = f"about {duration(left)} left"
            text = f"{verb} {min(pct, 99)}% · {when}"
        if q:
            text += f" · {plural(q, 'file')} need{'s' if q == 1 else ''} your answer"
    return ("BigMove · " + text)[:127]


def draw(pct=None, alert=None, size=64):
    """The tray picture: the BigMove bars, a progress strip while busy, and a dot
    when something needs the person (orange) or went wrong (red)."""
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    u = size / 64
    d.rounded_rectangle([0, 0, size - 1, size - 1], radius=int(14 * u), fill=DARK + (255,))
    bars = [(14, 30, 0.45), (27, 20, 0.7), (40, 10, 1.0)]       # x, top, strength
    bottom = 44 if pct is not None else 50
    for x, top, a in bars:
        colour = tuple(int(DARK[i] + (TEAL[i] - DARK[i]) * a) for i in range(3)) + (255,)
        d.rounded_rectangle([x * u, top * u, (x + 10) * u, bottom * u], radius=int(3 * u), fill=colour)
    if pct is not None:
        d.rounded_rectangle([8 * u, 50 * u, 56 * u, 56 * u], radius=int(3 * u), fill=(41, 49, 60, 255))
        w = max(0.0, min(1.0, pct / 100)) * 48
        if w >= 2:
            d.rounded_rectangle([8 * u, 50 * u, (8 + w) * u, 56 * u], radius=int(3 * u), fill=TEAL + (255,))
    if alert:
        d.ellipse([42 * u, 2 * u, 62 * u, 22 * u], fill=(ORANGE if alert == "ask" else RED) + (255,),
                  outline=DARK + (255,), width=max(1, int(2 * u)))
    return img


def check():
    """Used by --selftest: the tray library and its Windows part are inside the app."""
    if not AVAILABLE:
        return
    import pystray._win32  # noqa: F401  (loaded by name at run time, so check it is bundled)
    draw(50, "ask")


class Tray:
    """status() returns the job snapshot or None; hidden() says if the window is hidden."""

    def __init__(self, status, hidden, on_show, on_cancel, on_quit):
        self.status, self.hidden = status, hidden
        self.on_show, self.on_cancel, self.on_quit = on_show, on_cancel, on_quit
        self.icon = None
        self.alive = False
        self._look = None
        self._last_q = 0
        self._last_state = None
        self._last_ask_note = 0.0

    def start(self):
        import pystray
        item, menu = pystray.MenuItem, pystray.Menu
        self.icon = pystray.Icon("BigMove", draw(), "BigMove", menu=menu(
            item(lambda i: describe(self.status())[len("BigMove · "):] or "Ready", None, enabled=False),
            item("Show BigMove", lambda: self.on_show(), default=True),
            item("Cancel the transfer", lambda: self.on_cancel(),
                 enabled=lambda i: bool(self.status()) and self.status()["state"] in BUSY),
            menu.SEPARATOR,
            item("Quit BigMove", lambda: self.on_quit()),
        ))
        self.alive = True

        def setup(icon):
            icon.visible = True
            threading.Thread(target=self._watch, daemon=True).start()
        threading.Thread(target=lambda: self.icon.run(setup), daemon=True).start()

    def notify(self, text, title="BigMove"):
        try:
            if self.icon:
                self.icon.notify(text, title)
        except Exception:
            pass

    def stop(self):
        self.alive = False
        try:
            if self.icon:
                self.icon.stop()
        except Exception:
            pass

    def _watch(self):
        """Once a second: refresh the picture, the tooltip and the menu, and pop up a
        note when a file needs an answer or the transfer ends."""
        while self.alive:
            try:
                self._refresh()
            except Exception:
                pass
            time.sleep(1)

    def _refresh(self):
        s = self.status()
        state = s["state"] if s else None
        q = len(s.get("questions") or []) if s else 0
        pct = None
        if s and state in BUSY and s.get("total_bytes"):
            pct = int(s["done_bytes"] / s["total_bytes"] * 20) * 5          # 5% steps
        alert = "ask" if q else ("bad" if state == "failed" else None)
        look = (pct if state in BUSY else None, alert)
        if look != self._look:
            self.icon.icon = draw(*look)
            self._look = look
        self.icon.title = describe(s)
        self.icon.update_menu()

        now = time.time()
        if q > self._last_q and now - self._last_ask_note > 10:
            self._last_ask_note = now
            self.notify(f"{plural(q, 'file')} could not be copied and need{'s' if q == 1 else ''} your answer. "
                        "The other files keep going. Click the BigMove icon to decide.",
                        "BigMove needs you")
        self._last_q = q
        if state != self._last_state and state in ("done", "failed", "cancelled") and self.hidden():
            self.notify(describe(s)[len("BigMove · "):] + ". Click the BigMove icon to see the result.")
        self._last_state = state
