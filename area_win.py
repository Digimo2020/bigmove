"""The "Select area" screen on Windows: the frozen screen picture fills every monitor,
darkened. Drag a box with the mouse; the box shows at full brightness with its size.

With notes on (the default) letting go opens a small floating toolbar: move, dot, line, arrow,
box, circle and a text note, a few colours, undo, cancel and done. The icons are small and
grow smoothly when the mouse is over them. Enter or the check mark saves the picture with
the notes on it. With notes off, letting go takes the picture straight away.
Esc or right-click cancels.

Uses WinForms through pythonnet (already used by pywebview), so nothing extra is needed.
It reads the mouse and keys only while it is on screen: no global hotkeys, nothing that
could get in the way of Lightshot or other screenshot tools.
"""
import clr  # noqa: F401  (pythonnet: loads .NET)

clr.AddReference("System.Windows.Forms")
clr.AddReference("System.Drawing")

import annotate                                                       # noqa: E402
import lang                                                           # noqa: E402
from System import Array                                              # noqa: E402
from System.Drawing import (Bitmap, Brushes, Color, Font, FontStyle,  # noqa: E402
                            Graphics, GraphicsUnit, Pen, PointF, Rectangle, SolidBrush,
                            StringFormat, StringFormatFlags)
from System.Drawing.Drawing2D import GraphicsPath, LineCap, LineJoin, SmoothingMode  # noqa: E402
from System.Drawing.Imaging import ImageLockMode, PixelFormat         # noqa: E402
from System.Drawing.Text import TextRenderingHint                     # noqa: E402
from System.Windows.Forms import (Clipboard, Control, Cursors, Form,  # noqa: E402
                                  FormBorderStyle, FormStartPosition, Keys, MouseButtons, Timer)

GREEN = Color.FromArgb(255, 0, 198, 165)
MIN_SIZE = 4            # a click or a tiny wobble is not a box


def to_bitmap(img):
    """Pillow picture -> .NET Bitmap. The pixels are copied straight into the bitmap's
    memory in one go: handing them over byte by byte took seconds for a full screen."""
    import ctypes
    w, h = img.size
    data = img.convert("RGBA").tobytes("raw", "BGRA")        # the byte order Windows uses
    bmp = Bitmap(w, h, PixelFormat.Format32bppArgb)
    locked = bmp.LockBits(Rectangle(0, 0, w, h), ImageLockMode.WriteOnly, PixelFormat.Format32bppArgb)
    try:
        row = w * 4
        dst = int(locked.Scan0.ToInt64())
        if locked.Stride == row:
            ctypes.memmove(dst, data, row * h)
        else:                                                  # rows padded: copy one by one
            for y in range(h):
                ctypes.memmove(dst + y * locked.Stride, data[y * row:(y + 1) * row], row)
    finally:
        bmp.UnlockBits(locked)
    return bmp


def box_from_points(x0, y0, x1, y1):
    """Two corners in any order -> (left, top, right, bottom)."""
    return min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)


def _double_buffer(control):
    """Turn on drawing off-screen first (no flicker while dragging). The setting is
    'protected' in .NET, so it is reached by name."""
    from System.Reflection import BindingFlags
    prop = control.GetType().GetProperty("DoubleBuffered", BindingFlags.Instance | BindingFlags.NonPublic)
    prop.SetValue(control, True, None)


CELL = 36               # width of one toolbar button
SEP_W = 14              # width of a gap between button groups
TB_H = 46               # toolbar height
TB_PAD = 12             # space at both ends of the toolbar


def _col(rgb, a=255):
    return Color.FromArgb(int(a), int(rgb[0]), int(rgb[1]), int(rgb[2]))


def _rounded(x, y, w, h, r):
    """A rounded rectangle as a drawing path (floats everywhere: .NET has int and float versions)."""
    x, y, w, h = float(x), float(y), float(w), float(h)
    d = float(min(r * 2, w, h))
    path = GraphicsPath()
    path.AddArc(x, y, d, d, 180.0, 90.0)
    path.AddArc(x + w - d, y, d, d, 270.0, 90.0)
    path.AddArc(x + w - d, y + h - d, d, d, 0.0, 90.0)
    path.AddArc(x, y + h - d, d, d, 90.0, 90.0)
    path.CloseFigure()
    return path


def _points(pts):
    return Array[PointF]([PointF(float(x), float(y)) for x, y in pts])


def bitmap_to_pil(bmp):
    """.NET Bitmap (with see-through parts) -> Pillow RGBA picture."""
    import ctypes
    from PIL import Image
    w, h = bmp.Width, bmp.Height
    locked = bmp.LockBits(Rectangle(0, 0, w, h), ImageLockMode.ReadOnly, PixelFormat.Format32bppArgb)
    try:
        stride = locked.Stride
        data = ctypes.string_at(int(locked.Scan0.ToInt64()), stride * h)
    finally:
        bmp.UnlockBits(locked)
    return Image.frombuffer("RGBA", (w, h), data, "raw", "BGRA", stride, 1).copy()


class Painter:
    """Draws the notes. The very same code paints the live preview on the screen and the
    final picture, so what you see is what is saved."""

    def __init__(self):
        self.font = Font("Segoe UI", 18.0, FontStyle.Bold, GraphicsUnit.Pixel)
        self.fmt = StringFormat(StringFormat.GenericTypographic)
        self.fmt.FormatFlags = self.fmt.FormatFlags | StringFormatFlags.MeasureTrailingSpaces
        self.white_pen = Pen(Color.White, 2.0)
        self._pens, self._brushes = {}, {}

    def pen(self, rgb, width=annotate.STROKE):
        key = (tuple(rgb), width)
        p = self._pens.get(key)
        if p is None:
            p = Pen(_col(rgb), float(width))
            p.StartCap = LineCap.Round
            p.EndCap = LineCap.Round
            p.LineJoin = LineJoin.Round
            self._pens[key] = p
        return p

    def brush(self, rgb, alpha=255):
        key = (tuple(rgb), alpha)
        b = self._brushes.get(key)
        if b is None:
            b = self._brushes[key] = SolidBrush(_col(rgb, alpha))
        return b

    @staticmethod
    def prepare(g):
        g.SmoothingMode = SmoothingMode.AntiAlias
        g.TextRenderingHint = TextRenderingHint.AntiAlias

    def measure(self, g, text):
        size = g.MeasureString(text, self.font, PointF(0.0, 0.0), self.fmt)
        return float(size.Width), float(size.Height)

    def draw(self, g, s, clip, editing=False, caret=False):
        kind, col = s["kind"], s["color"]
        x0, y0 = s["p0"]
        x1, y1 = s.get("p1", s["p0"])
        if kind == "dot":
            r = annotate.DOT_R
            g.FillEllipse(self.brush(col), float(x0 - r), float(y0 - r), float(2 * r), float(2 * r))
            g.DrawEllipse(self.white_pen, float(x0 - r), float(y0 - r), float(2 * r), float(2 * r))
        elif kind == "line":
            g.DrawLine(self.pen(col), float(x0), float(y0), float(x1), float(y1))
        elif kind == "arrow":
            h = annotate.arrow_head((x0, y0), (x1, y1))
            g.DrawLine(self.pen(col), float(x0), float(y0), float(h["base"][0]), float(h["base"][1]))
            g.FillPolygon(self.brush(col), _points([h["tip"], h["left"], h["right"]]))
            g.DrawPolygon(self.pen(col, 2), _points([h["tip"], h["left"], h["right"]]))
        elif kind in ("box", "circle"):
            l, t, r, b = annotate.norm_rect((x0, y0), (x1, y1))
            if kind == "box":
                g.DrawRectangle(self.pen(col), float(l), float(t), float(r - l), float(b - t))
            else:
                g.DrawEllipse(self.pen(col), float(l), float(t), float(r - l), float(b - t))
        elif kind == "text":
            self._draw_text(g, s, clip, editing, caret)

    def _draw_text(self, g, s, clip, editing, caret):
        txt = s.get("text", "")
        shown = txt if (txt or not editing) else lang.t("Type a note")
        if not shown:
            return
        col = s["color"]
        tw, th = self.measure(g, shown)
        lay = annotate.callout_layout(s["p0"], max(tw, 8.0), th, clip)
        bx, by, bw, bh = lay["rect"]
        fill = self.brush(col)
        path = _rounded(bx, by, bw, bh, 8)
        g.FillPath(fill, path)
        path.Dispose()
        g.FillPolygon(fill, _points(lay["tail"]))
        ink = annotate.text_color(col)
        g.DrawString(shown, self.font, self.brush(ink, 255 if txt else 140), PointF(bx + 10.0, by + 6.0), self.fmt)
        if editing and caret:
            last = txt.split("\n")[-1]
            lw = self.measure(g, last)[0] if last else 0.0
            line_h = self.measure(g, "Mg")[1]
            cx = bx + 10.0 + lw + 1.0
            top = by + 6.0 + th - line_h
            g.DrawLine(self.pen(ink, 2), cx, top + 2.0, cx, top + line_h - 2.0)

    def free(self):
        for o in list(self._pens.values()) + list(self._brushes.values()) + [self.font, self.fmt, self.white_pen]:
            try:
                o.Dispose()
            except Exception:
                pass


class AreaSelector:
    """Owns the select window and its state. A plain WinForms Form with event handlers:
    pythonnet does not call Python methods that try to override OnPaint and friends."""

    def __init__(self, image, left, top, edit=False):
        """image: the whole-screen picture; left/top: where the virtual screen starts
        (it is negative when a monitor sits left of or above the main one).
        edit: after the drag, show the notes toolbar instead of taking the picture at once."""
        from PIL import ImageEnhance
        self.size_wh = image.size
        self.bright = to_bitmap(image)
        self.dark = to_bitmap(ImageEnhance.Brightness(image.convert("RGB")).enhance(0.45))
        self.start = None
        self.box = None             # (l, t, r, b) in picture pixels while dragging
        self.result = None          # the chosen box after letting go
        self.overlay = None         # the notes as a see-through Pillow picture the size of the box
        self.pen = Pen(GREEN, 2.0)
        self.font = Font("Segoe UI", 10.0, FontStyle.Bold)
        self.label_bg = SolidBrush(Color.FromArgb(220, 17, 18, 20))
        # notes
        self.edit = edit
        self.stage = "select"       # "select" while dragging the box, "edit" while adding notes
        self.painter = None
        self.shapes = []
        self.history = []           # the notes before each change, for Undo
        self.moving = None          # (index, note as it was, where the mouse went down)
        self.drawing = None
        self.text = None
        self.text_active = False
        self.tool = None
        self.color = annotate.PALETTE[0][1]
        self.items, self.tb = [], None
        self.hover = self.pressed = None
        self.caret_on, self.ticks = True, 0
        self.timer = None
        self._res = []              # little drawing objects to free at the end

        f = self.form = Form()
        f.Text = "Digimo Toolbox - select area"
        f.FormBorderStyle = getattr(FormBorderStyle, "None")
        f.StartPosition = FormStartPosition.Manual
        f.Bounds = Rectangle(left, top, image.width, image.height)
        f.TopMost = True
        f.ShowInTaskbar = False
        f.KeyPreview = True
        f.Cursor = Cursors.Cross
        f.BackColor = Color.Black
        _double_buffer(f)
        f.Paint += self.on_paint
        f.MouseDown += self.on_mouse_down
        f.MouseMove += self.on_mouse_move
        f.MouseUp += self.on_mouse_up
        f.KeyDown += self.on_key_down
        f.KeyPress += self.on_key_press
        f.Shown += self.on_shown

    # -- drawing -----------------------------------------------------------
    def on_paint(self, sender, e):
        g = e.Graphics
        g.DrawImageUnscaled(self.dark, 0, 0)
        if self.box:
            l, t, r, b = self.box
            rect = Rectangle(l, t, r - l, b - t)
            g.DrawImage(self.bright, rect, rect, GraphicsUnit.Pixel)
            if self.stage == "edit":
                Painter.prepare(g)
                g.SetClip(rect)
                for s in self.shapes:
                    self.painter.draw(g, s, self.box)
                if self.drawing:
                    self.painter.draw(g, self.drawing, self.box)
                if self.text_active:
                    self.painter.draw(g, self.text, self.box, editing=True, caret=self.caret_on)
                g.ResetClip()
            g.DrawRectangle(self.pen, rect)
            text = "%d x %d" % (r - l, b - t)
            size = g.MeasureString(text, self.font)
            ly = t - int(size.Height) - 6 if t > size.Height + 8 else b + 4
            if self.stage == "edit" and self.tb is not None and ly >= self.tb.Y - 4 and ly <= self.tb.Bottom:
                ly = t - int(size.Height) - 6 if t > size.Height + 8 else ly
            g.FillRectangle(self.label_bg, l, ly, int(size.Width) + 10, int(size.Height) + 4)
            g.DrawString(text, self.font, Brushes.White, float(l + 5), float(ly + 2))
        if self.stage == "edit":
            self._paint_hint(g, lang.t("Pick a tool and mark the picture.   Enter or the check mark = save and copy.   Esc = cancel"))
            self.paint_toolbar(g)
        elif not self.box:
            self._paint_hint(g, lang.t("Drag a box over the part you want.   Esc = cancel"))

    def _paint_hint(self, g, hint):
        size = g.MeasureString(hint, self.font)
        x = int((self.form.Width - size.Width) / 2)
        g.FillRectangle(self.label_bg, x - 10, 24, int(size.Width) + 20, int(size.Height) + 12)
        g.DrawString(hint, self.font, Brushes.White, float(x), 30.0)

    def _redraw(self, old, new):
        """Repaint only around the old and new box (plus room for the size label)."""
        boxes = [b for b in (old, new) if b]
        if not boxes:
            self.form.Invalidate()
            return
        l = min(b[0] for b in boxes) - 4
        t = min(b[1] for b in boxes) - 40
        r = max(b[2] for b in boxes) + 140
        btm = max(b[3] for b in boxes) + 40
        self.form.Invalidate(Rectangle(l, t, r - l, btm - t))
        self.form.Invalidate(Rectangle(0, 0, self.form.Width, 80))     # the hint at the top

    def _inv_box(self):
        l, t, r, b = self.box
        self.form.Invalidate(Rectangle(l - 3, t - 3, r - l + 6, b - t + 6))

    def _inv_shapes(self, *shapes):
        for s in shapes:
            if not s:
                continue
            if s["kind"] == "text":
                self._inv_box()
            else:
                l, t, r, b = annotate.shape_bounds(s)
                self.form.Invalidate(Rectangle(l, t, r - l, b - t))

    # -- the notes toolbar ---------------------------------------------------
    def enter_edit(self):
        """The box is chosen: show the toolbar and wait for notes."""
        self.stage = "edit"
        self.painter = Painter()
        items = [dict(kind="tool", id=i, label=lang.t(lab)) for i, lab in annotate.TOOLS]
        items.append(dict(kind="sep"))
        items += [dict(kind="color", id=n, rgb=c, label=lang.t(n)) for n, c in annotate.PALETTE]
        items.append(dict(kind="sep"))
        items += [dict(kind="action", id="undo", label=lang.t("Undo  (Ctrl+Z)")),
                  dict(kind="action", id="cancel", label=lang.t("Cancel  (Esc)")),
                  dict(kind="action", id="done", label=lang.t("Save and copy  (Enter)"))]
        for it in items:
            it["w"] = SEP_W if it["kind"] == "sep" else CELL
            it["scale"] = 1.0
        self.items = items
        self.place_toolbar()
        t = self.timer = Timer()
        t.Interval = 15
        t.Tick += self.on_tick
        t.Start()
        self.form.Cursor = Cursors.Default
        self.form.Invalidate()

    def place_toolbar(self):
        l, t, r, b = self.box
        sw, sh = self.size_wh
        total = TB_PAD * 2 + sum(it["w"] for it in self.items)
        x = max(8, min(r - total, sw - total - 8))
        y = b + 12
        if y + TB_H > sh - 8:
            y = t - TB_H - 12
            if y < 8:
                y = b - TB_H - 12
        self.tb = Rectangle(int(x), int(y), int(total), TB_H)
        cx = self.tb.X + TB_PAD
        for it in self.items:
            it["cx"] = cx + it["w"] / 2.0
            cx += it["w"]

    def tb_area(self):
        tb = self.tb
        return Rectangle(tb.X - 90, tb.Y - 44, tb.Width + 180, tb.Height + 88)

    def hit(self, x, y):
        tb = self.tb
        if tb is None or y < tb.Y or y > tb.Bottom:
            return None
        for i, it in enumerate(self.items):
            if it["kind"] != "sep" and abs(x - it["cx"]) <= it["w"] / 2.0:
                return i
        return None

    def is_selected(self, it):
        return (it["kind"] == "tool" and it["id"] == self.tool) or \
               (it["kind"] == "color" and tuple(it["rgb"]) == tuple(self.color))

    def on_tick(self, sender, e):
        """Runs about 60 times a second while notes are open: eases each icon towards its
        size (bigger under the mouse), and blinks the text cursor."""
        changed = False
        for i, it in enumerate(self.items):
            if it["kind"] == "sep":
                continue
            target = 1.5 if i == self.hover else (1.15 if self.is_selected(it) else 1.0)
            cur = it["scale"]
            nxt = cur + (target - cur) * 0.32
            if abs(target - nxt) < 0.004:
                nxt = target
            if nxt != cur:
                it["scale"], changed = nxt, True
        if changed:
            self.form.Invalidate(self.tb_area())
        self.ticks += 1
        if self.text_active and self.ticks % 32 == 0:
            self.caret_on = not self.caret_on
            self._inv_box()

    def paint_toolbar(self, g):
        Painter.prepare(g)
        tb = self.tb
        shadow = SolidBrush(Color.FromArgb(70, 0, 0, 0))
        bg = SolidBrush(Color.FromArgb(240, 24, 26, 30))
        edge = Pen(Color.FromArgb(90, 255, 255, 255), 1.0)
        p = _rounded(tb.X, tb.Y + 3, tb.Width, tb.Height, tb.Height / 2.0)
        g.FillPath(shadow, p)
        p.Dispose()
        p = _rounded(tb.X, tb.Y, tb.Width, tb.Height, tb.Height / 2.0)
        g.FillPath(bg, p)
        g.DrawPath(edge, p)
        p.Dispose()
        cy = tb.Y + tb.Height / 2.0
        for i, it in enumerate(self.items):
            if it["kind"] == "sep":
                g.DrawLine(edge, float(it["cx"]), cy - 11.0, float(it["cx"]), cy + 11.0)
            else:
                self.draw_icon(g, it, it["cx"], cy, i == self.hover)
        if self.hover is not None:
            self.draw_tip(g, self.items[self.hover])
        for o in (shadow, bg, edge):
            o.Dispose()

    def draw_tip(self, g, it):
        text = it["label"]
        size = g.MeasureString(text, self.font)
        w, h = size.Width + 16, size.Height + 6
        x = it["cx"] - w / 2
        x = max(4.0, min(x, self.size_wh[0] - w - 4))
        y = self.tb.Y - h - 14 if self.tb.Y > h + 30 else self.tb.Bottom + 14
        p = _rounded(x, y, w, h, 7)
        g.FillPath(self.label_bg, p)
        p.Dispose()
        g.DrawString(text, self.font, Brushes.White, float(x + 8), float(y + 3))

    def draw_icon(self, g, it, cx, cy, hovered):
        sc, kind = it["scale"], it["kind"]
        u = sc
        if kind == "color":
            r = 7.0 * sc
            b = SolidBrush(_col(it["rgb"]))
            g.FillEllipse(b, float(cx - r), float(cy - r), 2 * r, 2 * r)
            b.Dispose()
            if self.is_selected(it):
                ring = Pen(Color.White, 2.0)
                g.DrawEllipse(ring, float(cx - r - 3.5), float(cy - r - 3.5), 2 * r + 7, 2 * r + 7)
                ring.Dispose()
            return
        rad = min(17.5, 13.0 + 9.0 * (sc - 1.0))
        accent = it["id"] == "done" or self.is_selected(it)
        if accent or hovered:
            b = SolidBrush(GREEN if accent else Color.FromArgb(46, 255, 255, 255))
            g.FillEllipse(b, float(cx - rad), float(cy - rad), 2 * rad, 2 * rad)
            b.Dispose()
        ink = Color.FromArgb(255, 244, 246, 248)
        pen = Pen(ink, 1.8 * sc)
        pen.StartCap = LineCap.Round
        pen.EndCap = LineCap.Round
        pen.LineJoin = LineJoin.Round
        fill = SolidBrush(ink)

        def P(x, y):
            return (cx + x * u, cy + y * u)

        def line(a, b):
            g.DrawLine(pen, float(a[0]), float(a[1]), float(b[0]), float(b[1]))

        i = it["id"]
        if i == "move":                                     # a cross with four arrow heads
            line(P(-8, 0), P(8, 0))
            line(P(0, -8), P(0, 8))
            for sx, sy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                tip = P(8 * sx, 8 * sy)
                line(tip, P(5 * sx + 3 * sy, 5 * sy + 3 * sx))
                line(tip, P(5 * sx - 3 * sy, 5 * sy - 3 * sx))
        elif i == "dot":
            g.FillEllipse(fill, float(cx - 5 * u), float(cy - 5 * u), 10.0 * u, 10.0 * u)
        elif i == "line":
            line(P(-7, 7), P(7, -7))
        elif i == "arrow":
            h = annotate.arrow_head(P(-7, 7), P(7, -7), 9 * u, 4.2 * u)
            line(P(-7, 7), h["base"])
            g.FillPolygon(fill, _points([h["tip"], h["left"], h["right"]]))
        elif i == "box":
            path = _rounded(cx - 7 * u, cy - 5.5 * u, 14 * u, 11 * u, 2 * u)
            g.DrawPath(pen, path)
            path.Dispose()
        elif i == "circle":
            g.DrawEllipse(pen, float(cx - 7 * u), float(cy - 7 * u), 14.0 * u, 14.0 * u)
        elif i == "text":
            line(P(-6, -6), P(6, -6))
            line(P(0, -6), P(0, 7))
            line(P(-6, -6), P(-6, -3))
            line(P(6, -6), P(6, -3))
        elif i == "undo":
            g.DrawBezier(pen, PointF(*map(float, P(-2, -3))), PointF(*map(float, P(7, -6))),
                         PointF(*map(float, P(8, 6))), PointF(*map(float, P(-3, 5))))
            g.FillPolygon(fill, _points([P(-8, -3), P(-2.5, -8), P(-2.5, 2)]))
        elif i == "cancel":
            line(P(-5, -5), P(5, 5))
            line(P(-5, 5), P(5, -5))
        elif i == "done":
            g.DrawLines(pen, _points([P(-6, 0), P(-2, 4.5), P(6, -5)]))
        pen.Dispose()
        fill.Dispose()

    # -- mouse and keys ------------------------------------------------------
    def on_mouse_down(self, sender, e):
        if self.stage == "edit":
            return self.edit_mouse_down(e)
        if e.Button == MouseButtons.Right:
            self.cancel()
        elif e.Button == MouseButtons.Left:
            self.start = (e.X, e.Y)

    def on_mouse_move(self, sender, e):
        if self.stage == "edit":
            return self.edit_mouse_move(e)
        if self.start is None:
            return
        old = self.box
        x = max(0, min(e.X, self.size_wh[0]))
        y = max(0, min(e.Y, self.size_wh[1]))
        self.box = box_from_points(self.start[0], self.start[1], x, y)
        self._redraw(old, self.box)

    def on_mouse_up(self, sender, e):
        if self.stage == "edit":
            return self.edit_mouse_up(e)
        if e.Button != MouseButtons.Left or self.start is None:
            return
        self.on_mouse_move(sender, e)
        box, self.start = self.box, None
        if box and box[2] - box[0] >= MIN_SIZE and box[3] - box[1] >= MIN_SIZE:
            if self.edit:
                self.enter_edit()           # keep going: add notes, then save
            else:
                self.result = box
                self.form.Close()
        else:
            old, self.box = self.box, None          # too small: start again
            self._redraw(old, None)

    def inside_box(self, x, y):
        l, t, r, b = self.box
        return l <= x <= r and t <= y <= b

    def shift_down(self):
        return bool(int(Control.ModifierKeys) & int(Keys.Shift))

    def edit_cursor(self, x, y):
        if self.tool and self.inside_box(x, y) and self.hit(x, y) is None and not (self.tb.Contains(x, y)):
            if self.tool == "move":
                want = Cursors.SizeAll if self.moving or self.note_at(x, y) is not None else Cursors.Default
            else:
                want = Cursors.IBeam if self.tool == "text" else Cursors.Cross
        else:
            want = Cursors.Default
        if self.form.Cursor != want:
            self.form.Cursor = want

    def note_at(self, x, y):
        """The number of the topmost note under the mouse, or None."""
        for i in range(len(self.shapes) - 1, -1, -1):
            s, bubble = self.shapes[i], None
            if s["kind"] == "text":
                g = self.form.CreateGraphics()
                try:
                    tw, th = self.painter.measure(g, s["text"])
                finally:
                    g.Dispose()
                bubble = annotate.callout_layout(s["p0"], max(tw, 8.0), th, self.box)["rect"]
            if annotate.hit_shape(s, (x, y), bubble):
                return i
        return None

    def remember(self):
        self.history.append(list(self.shapes))

    def edit_mouse_down(self, e):
        if e.Button == MouseButtons.Right:
            self.cancel()
            return
        if e.Button != MouseButtons.Left:
            return
        i = self.hit(e.X, e.Y)
        if i is not None:
            self.pressed = i
            return
        if self.tb.Contains(e.X, e.Y):
            return
        if self.text_active:
            self.commit_text()                      # clicking away finishes the note
        if not self.tool or not self.inside_box(e.X, e.Y):
            return
        p = annotate.clamp_point((e.X, e.Y), self.box)
        kind = self.tool
        if kind == "move":
            i = self.note_at(e.X, e.Y)
            if i is not None:
                self.moving = (i, self.shapes[i], (e.X, e.Y))
        elif kind == "text":
            self.text = {"kind": "text", "color": self.color, "p0": p, "text": ""}
            self.text_active, self.caret_on = True, True
            self._inv_box()
        elif kind == "dot":
            s = {"kind": "dot", "color": self.color, "p0": p}
            self.remember()
            self.shapes.append(s)
            self._inv_shapes(s)
        else:
            self.drawing = {"kind": kind, "color": self.color, "p0": p, "p1": p}

    def edit_mouse_move(self, e):
        i = self.hit(e.X, e.Y)
        if i != self.hover:
            self.hover = i
        if self.moving:
            i, before, start = self.moving
            if self.shapes[i] is before:
                self.remember()                         # one Undo step for the whole drag
            old = self.shapes[i]
            self.shapes[i] = annotate.move_shape(before, e.X - start[0], e.Y - start[1], self.box)
            self._inv_shapes(old, self.shapes[i])
        elif self.drawing:
            old = dict(self.drawing)
            p = annotate.clamp_point((e.X, e.Y), self.box)
            if self.shift_down():
                p = annotate.clamp_point(annotate.constrain(self.drawing["kind"], self.drawing["p0"], p), self.box)
            self.drawing["p1"] = p
            self._inv_shapes(old, self.drawing)
        self.edit_cursor(e.X, e.Y)

    def edit_mouse_up(self, e):
        if e.Button != MouseButtons.Left:
            return
        self.moving = None
        if self.pressed is not None:
            i, self.pressed = self.pressed, None
            if self.hit(e.X, e.Y) == i:
                self.activate(self.items[i])
            return
        if self.drawing:
            d, self.drawing = self.drawing, None
            if annotate.long_enough(d["kind"], d["p0"], d["p1"]):
                self.remember()
                self.shapes.append(d)
            self._inv_shapes(d)

    def activate(self, it):
        kind, i = it["kind"], it["id"]
        if kind == "tool":
            self.commit_text()
            self.tool = None if self.tool == i else i
            self.form.Invalidate(self.tb_area())
        elif kind == "color":
            self.color = tuple(it["rgb"])
            if self.text_active:
                self.text["color"] = self.color
                self._inv_box()
            self.form.Invalidate(self.tb_area())
        elif i == "undo":
            self.undo()
        elif i == "cancel":
            self.cancel()
        elif i == "done":
            self.finish()

    def commit_text(self):
        if not self.text_active:
            return
        txt = self.text["text"].strip()
        if txt:
            s = dict(self.text, text=txt, p1=self.text["p0"])
            self.remember()
            self.shapes.append(s)
        self.text, self.text_active = None, False
        self._inv_box()

    def cancel_text(self):
        self.text, self.text_active = None, False
        self._inv_box()

    def undo(self):
        if self.text_active:
            return
        if self.history and not self.moving:
            self.shapes = self.history.pop()
            self._inv_box()

    def finish(self):
        """Save and copy: the notes are drawn on a see-through picture the size of the box."""
        self.commit_text()
        if self.shapes:
            self.overlay = self.render_overlay()
        self.result = self.box
        self.form.Close()

    def render_overlay(self):
        l, t, r, b = self.box
        bmp = Bitmap(r - l, b - t, PixelFormat.Format32bppArgb)
        g = Graphics.FromImage(bmp)
        try:
            g.Clear(Color.Transparent)
            g.TranslateTransform(float(-l), float(-t))
            Painter.prepare(g)
            for s in self.shapes:
                self.painter.draw(g, s, self.box)
        finally:
            g.Dispose()
        try:
            return bitmap_to_pil(bmp)
        finally:
            bmp.Dispose()

    def on_key_down(self, sender, e):
        k = e.KeyCode
        if self.stage != "edit":
            if k == Keys.Escape:
                self.cancel()
            return
        if self.text_active:
            if k == Keys.Escape:
                self.cancel_text()
            elif k == Keys.Return:
                if e.Shift:
                    self.text["text"] += "\n"
                    self._inv_box()
                else:
                    self.commit_text()
            elif k == Keys.Back:
                self.text["text"] = self.text["text"][:-1]
                self._inv_box()
            elif k == Keys.V and e.Control:
                try:
                    clip = (Clipboard.GetText() or "").replace("\r\n", "\n").replace("\r", "\n")
                except Exception:
                    clip = ""
                self.text["text"] = (self.text["text"] + clip)[:300]
                self._inv_box()
            else:
                return
            e.Handled = True
            e.SuppressKeyPress = True
            return
        if k == Keys.Escape:
            self.cancel()
        elif k == Keys.Return:
            self.finish()
        elif k == Keys.Z and e.Control:
            self.undo()
        else:
            return
        e.Handled = True
        e.SuppressKeyPress = True

    def on_key_press(self, sender, e):
        if self.stage == "edit" and self.text_active:
            ch = e.KeyChar
            if ch and ord(ch) >= 32 and len(self.text["text"]) < 300:
                self.text["text"] += ch
                self._inv_box()
            e.Handled = True

    def on_shown(self, sender, e):
        # Windows may hand a program's first window the "start hidden" setting it was
        # launched with; this screen must always be seen, so show it plainly.
        import ctypes
        ctypes.windll.user32.ShowWindow(ctypes.c_void_p(int(self.form.Handle.ToInt64())), 5)   # SW_SHOW
        self.form.Activate()

    def cancel(self):
        self.result = None
        self.overlay = None
        self.form.Close()

    def free(self):
        if self.timer is not None:
            try:
                self.timer.Stop()
                self.timer.Dispose()
            except Exception:
                pass
        if self.painter is not None:
            self.painter.free()
        for x in (self.bright, self.dark, self.pen, self.font, self.label_bg, self.form):
            try:
                x.Dispose()
            except Exception:
                pass


def _per_monitor_dpi():
    """Make the window we are about to create use real screen pixels, so the box
    matches the picture exactly on scaled (125%, 150%) and mixed monitors.
    Returns the old setting, to put back afterwards."""
    import ctypes
    try:
        f = ctypes.windll.user32.SetThreadDpiAwarenessContext
        f.restype = ctypes.c_void_p
        f.argtypes = [ctypes.c_void_p]
        return f(ctypes.c_void_p(-4))           # PER_MONITOR_AWARE_V2
    except Exception:
        return None


def _restore_dpi(old):
    if old:
        import ctypes
        try:
            ctypes.windll.user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(old))
        except Exception:
            pass


def virtual_screen_origin():
    """Top-left corner of all monitors together, in real pixels."""
    import ctypes
    old = _per_monitor_dpi()
    try:
        u32 = ctypes.windll.user32
        return u32.GetSystemMetrics(76), u32.GetSystemMetrics(77)   # SM_XVIRTUALSCREEN, SM_YVIRTUALSCREEN
    finally:
        _restore_dpi(old)


def select_area(image, edit=False):
    """Show the select screen over everything and wait. Returns (l, t, r, b) in picture
    pixels, or None when cancelled. With edit=True the user can add notes after the drag, and
    the answer is {"box": (l, t, r, b), "overlay": Pillow picture or None} instead.
    Must run on a WinForms UI thread (or a plain thread with no window loop: ShowDialog
    brings its own)."""
    old = _per_monitor_dpi()
    try:
        left, top = virtual_screen_origin()
        sel = AreaSelector(image, left, top, edit)
    finally:
        _restore_dpi(old)
    try:
        sel.form.ShowDialog()
        if sel.result is None:
            return None
        return {"box": sel.result, "overlay": sel.overlay} if edit else sel.result
    finally:
        sel.free()


def select_area_own_thread(image, edit=False):
    """Run the select screen on a thread of its own, set up the way Windows windows
    need (STA). Used when the app's buttons or tray ask for it, so the main window's
    own thread is never blocked."""
    from System.Threading import ApartmentState, Thread, ThreadStart
    out = {}

    def run():
        try:
            out["box"] = select_area(image, edit)
        except Exception as e:          # handed back to the caller below
            out["error"] = e

    t = Thread(ThreadStart(run))
    t.SetApartmentState(ApartmentState.STA)
    t.IsBackground = True
    t.Start()
    t.Join()
    if "error" in out:
        raise out["error"]
    return out.get("box")
