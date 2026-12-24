"""The "Pick a color" screen on Windows: the frozen screen picture fills every monitor.
A magnifier follows the mouse and shows the pixels around it, with the colour under the
centre. Click (or Enter) to take it. Arrow keys move one pixel (Shift: ten). Esc or
right-click cancels.

Same building blocks as area_win (WinForms through pythonnet). No hotkeys, nothing global.
"""
import area_win
import lang
from area_win import _per_monitor_dpi, _restore_dpi, to_bitmap, virtual_screen_origin

from System.Drawing import (Brushes, Color, Font, FontStyle, GraphicsUnit, Pen,  # noqa: E402
                            Point, Rectangle, SolidBrush)
from System.Drawing.Drawing2D import InterpolationMode, PixelOffsetMode       # noqa: E402
from System.Windows.Forms import (Cursor, Cursors, Form, FormBorderStyle,      # noqa: E402
                                  FormStartPosition, Keys, MouseButtons)

ZOOM = 12           # each screen pixel becomes 12 x 12 in the magnifier
SPAN = 11           # 11 x 11 pixels shown (odd, so there is a middle one)
LOUPE = ZOOM * SPAN
GAP = 26            # distance from the mouse to the magnifier
LABEL_H = 34


class PickSelector:
    def __init__(self, image, left, top):
        self.image = image.convert("RGB")
        self.w, self.h = self.image.size
        self.bitmap = to_bitmap(self.image)
        self.pos = None              # mouse position in picture pixels
        self.result = None           # (x, y, (r, g, b)) after a pick

        self.pen_dark = Pen(Color.FromArgb(255, 17, 18, 20), 2.0)
        self.pen_light = Pen(Color.White, 1.0)
        self.font = Font("Segoe UI", 10.0, FontStyle.Bold)
        self.label_bg = SolidBrush(Color.FromArgb(235, 17, 18, 20))

        f = self.form = Form()
        f.Text = "Digimo Toolbox - pick a color"
        f.FormBorderStyle = getattr(FormBorderStyle, "None")
        f.StartPosition = FormStartPosition.Manual
        f.Bounds = Rectangle(left, top, self.w, self.h)
        f.TopMost = True
        f.ShowInTaskbar = False
        f.KeyPreview = True
        f.Cursor = Cursors.Cross
        f.BackColor = Color.Black
        area_win._double_buffer(f)
        f.Paint += self.on_paint
        f.MouseMove += self.on_mouse_move
        f.MouseDown += self.on_mouse_down
        f.KeyDown += self.on_key_down
        f.Shown += self.on_shown

    # -- what is where ---------------------------------------------------------
    def color_at(self, x, y):
        return self.image.getpixel((max(0, min(self.w - 1, x)), max(0, min(self.h - 1, y))))

    def loupe_rect(self, x, y):
        """Where the magnifier and its label go: below-right of the mouse, flipped near edges."""
        lx = x + GAP if x + GAP + LOUPE < self.w else x - GAP - LOUPE
        ly = y + GAP if y + GAP + LOUPE + LABEL_H < self.h else y - GAP - LOUPE - LABEL_H
        return Rectangle(lx, ly, LOUPE, LOUPE + LABEL_H)

    # -- drawing ---------------------------------------------------------------
    def on_paint(self, sender, e):
        g = e.Graphics
        g.DrawImageUnscaled(self.bitmap, 0, 0)
        hint = lang.t("Click to pick a color.   Arrow keys = 1 pixel.   Esc = cancel")
        size = g.MeasureString(hint, self.font)
        hx = int((self.w - size.Width) / 2)
        g.FillRectangle(self.label_bg, hx - 10, 24, int(size.Width) + 20, int(size.Height) + 12)
        g.DrawString(hint, self.font, Brushes.White, float(hx), 30.0)
        if self.pos is None:
            return
        x, y = self.pos
        r = self.loupe_rect(x, y)
        half = SPAN // 2
        g.InterpolationMode = InterpolationMode.NearestNeighbor
        g.PixelOffsetMode = PixelOffsetMode.Half
        g.FillRectangle(Brushes.Black, r.X, r.Y, LOUPE, LOUPE)
        g.DrawImage(self.bitmap, Rectangle(r.X, r.Y, LOUPE, LOUPE),
                    Rectangle(x - half, y - half, SPAN, SPAN), GraphicsUnit.Pixel)
        g.PixelOffsetMode = PixelOffsetMode.Default
        cx, cy = r.X + half * ZOOM, r.Y + half * ZOOM          # the middle pixel
        g.DrawRectangle(self.pen_dark, cx - 1, cy - 1, ZOOM + 2, ZOOM + 2)
        g.DrawRectangle(self.pen_light, cx, cy, ZOOM, ZOOM)
        g.DrawRectangle(self.pen_dark, r.X, r.Y, LOUPE, LOUPE)
        # label: swatch + hex
        rgb = self.color_at(x, y)
        ly = r.Y + LOUPE
        g.FillRectangle(self.label_bg, r.X, ly, LOUPE + 1, LABEL_H)
        with_swatch = SolidBrush(Color.FromArgb(255, *rgb))
        g.FillRectangle(with_swatch, r.X + 8, ly + 8, 18, 18)
        with_swatch.Dispose()
        g.DrawRectangle(self.pen_light, r.X + 8, ly + 8, 18, 18)
        g.DrawString("#%02X%02X%02X" % rgb, self.font, Brushes.White, float(r.X + 34), float(ly + 7))

    def _move_to(self, x, y):
        x, y = max(0, min(self.w - 1, x)), max(0, min(self.h - 1, y))
        old = self.pos
        self.pos = (x, y)
        for p in (old, self.pos):
            if p:
                r = self.loupe_rect(*p)
                self.form.Invalidate(Rectangle(r.X - 4, r.Y - 4, r.Width + 10, r.Height + 10))

    # -- mouse and keys --------------------------------------------------------
    def on_mouse_move(self, sender, e):
        self._move_to(e.X, e.Y)

    def on_mouse_down(self, sender, e):
        if e.Button == MouseButtons.Right:
            self.cancel()
        elif e.Button == MouseButtons.Left:
            self._move_to(e.X, e.Y)
            self.pick()

    def on_key_down(self, sender, e):
        if e.KeyCode == Keys.Escape:
            self.cancel()
            return
        if e.KeyCode == Keys.Enter and self.pos:
            self.pick()
            return
        step = 10 if e.Shift else 1
        dx = {Keys.Left: -step, Keys.Right: step}.get(e.KeyCode, 0)
        dy = {Keys.Up: -step, Keys.Down: step}.get(e.KeyCode, 0)
        if (dx or dy) and self.pos:
            x, y = self.pos[0] + dx, self.pos[1] + dy
            Cursor.Position = self.form.PointToScreen(Point(x, y))
            self._move_to(x, y)
            e.Handled = True

    def on_shown(self, sender, e):
        import ctypes
        ctypes.windll.user32.ShowWindow(ctypes.c_void_p(int(self.form.Handle.ToInt64())), 5)
        self.form.Activate()
        p = self.form.PointToClient(Cursor.Position)
        self._move_to(p.X, p.Y)

    def pick(self):
        x, y = self.pos
        self.result = (x, y, tuple(self.color_at(x, y)))
        self.form.Close()

    def cancel(self):
        self.result = None
        self.form.Close()

    def free(self):
        for o in (self.bitmap, self.pen_dark, self.pen_light, self.font, self.label_bg, self.form):
            try:
                o.Dispose()
            except Exception:
                pass


def pick_color(image):
    """Show the pick screen over everything and wait. Returns (x, y, (r, g, b)) or None."""
    old = _per_monitor_dpi()
    try:
        left, top = virtual_screen_origin()
        sel = PickSelector(image, left, top)
    finally:
        _restore_dpi(old)
    try:
        sel.form.ShowDialog()
        return sel.result
    finally:
        sel.free()


def pick_color_own_thread(image):
    """Same, on a window thread of its own (STA), like area_win.select_area_own_thread."""
    from System.Threading import ApartmentState, Thread, ThreadStart
    out = {}

    def run():
        try:
            out["r"] = pick_color(image)
        except Exception as e:
            out["error"] = e

    t = Thread(ThreadStart(run))
    t.SetApartmentState(ApartmentState.STA)
    t.IsBackground = True
    t.Start()
    t.Join()
    if "error" in out:
        raise out["error"]
    return out.get("r")
