"""Shape maths for the screenshot notes: dot, line, arrow, box, circle and a text callout.
Plain Python with no window code, so it can be tested anywhere. area_win.py draws with it.

A "shape" is a dict:  {"kind": "arrow", "color": (r, g, b), "p0": (x, y), "p1": (x, y), "text": ""}
"""
import math

# (name, colour) shown as little dots in the toolbar
PALETTE = [
    ("Red", (239, 68, 68)),
    ("Amber", (255, 183, 3)),
    ("Green", (0, 198, 165)),
    ("Blue", (59, 130, 246)),
    ("White", (255, 255, 255)),
]
# (id, label) in toolbar order
TOOLS = [
    ("move", "Move"),
    ("dot", "Dot"),
    ("line", "Line"),
    ("arrow", "Arrow"),
    ("box", "Box"),
    ("circle", "Circle"),
    ("text", "Text"),
]
STROKE = 4          # line width in picture pixels
DOT_R = 8           # radius of the dot
ARROW_HEAD = 20     # length of the arrow head
MIN_DRAG = 6        # a smaller drag than this is a click, not a shape


def norm_rect(p0, p1):
    """Two corners in any order -> (left, top, right, bottom)."""
    return min(p0[0], p1[0]), min(p0[1], p1[1]), max(p0[0], p1[0]), max(p0[1], p1[1])


def clamp_point(p, box):
    l, t, r, b = box
    return max(l, min(r, p[0])), max(t, min(b, p[1]))


def constrain(kind, p0, p1):
    """Shift held while dragging: lines snap to 45 degree steps, boxes and circles stay square."""
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    if kind in ("line", "arrow"):
        length = math.hypot(dx, dy)
        if length == 0:
            return p1
        step = math.pi / 4
        ang = round(math.atan2(dy, dx) / step) * step
        return p0[0] + math.cos(ang) * length, p0[1] + math.sin(ang) * length
    if kind in ("box", "circle"):
        s = max(abs(dx), abs(dy))
        return p0[0] + (s if dx >= 0 else -s), p0[1] + (s if dy >= 0 else -s)
    return p1


def long_enough(kind, p0, p1):
    """Dots and text notes are placed by a click; the others need a real drag."""
    if kind in ("dot", "text"):
        return True
    return max(abs(p1[0] - p0[0]), abs(p1[1] - p0[1])) >= MIN_DRAG


def arrow_head(p0, p1, head_len=ARROW_HEAD, half_w=None):
    """The three corners of the arrow head at p1, and where the shaft should end."""
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    length = math.hypot(dx, dy)
    if length == 0:
        return {"tip": p1, "left": p1, "right": p1, "base": p1}
    ux, uy = dx / length, dy / length
    head_len = min(head_len, length)
    half_w = head_len * 0.45 if half_w is None else half_w
    bx, by = p1[0] - ux * head_len, p1[1] - uy * head_len
    nx, ny = -uy, ux
    return {"tip": p1, "left": (bx + nx * half_w, by + ny * half_w),
            "right": (bx - nx * half_w, by - ny * half_w), "base": (bx, by)}


def text_color(rgb):
    """Black or white text, whichever reads better on this colour."""
    r, g, b = rgb
    return (17, 18, 20) if (r * 299 + g * 587 + b * 114) / 1000 > 150 else (255, 255, 255)


def callout_layout(anchor, text_w, text_h, clip, pad_x=10, pad_y=6, gap=14, tail_w=18):
    """Where the text bubble goes. The tail tip is the spot the user clicked. The bubble
    sits above it, or below when there is no room, and stays inside the picture.
    Returns {"rect": (x, y, w, h), "tail": [(x, y), tip, (x, y)], "below": bool}."""
    l, t, r, b = clip
    w, h = text_w + 2 * pad_x, text_h + 2 * pad_y
    ax, ay = anchor
    x = ax - 18
    x = min(x, r - 4 - w)
    x = max(x, l + 4)
    below = ay - gap - h < t + 4
    y = ay + gap if below else ay - gap - h
    y = max(t + 4, min(y, b - 4 - h))
    edge_y = y if below else y + h
    cx = max(x + 14, min(x + w - 14, ax))
    return {"rect": (x, y, w, h),
            "tail": [(cx - tail_w / 2, edge_y), (ax, ay), (cx + tail_w / 2, edge_y)],
            "below": below}


def _near_line(p, a, b, reach):
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = dx * dx + dy * dy
    t = 0 if length == 0 else max(0, min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length))
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy) <= reach


def hit_shape(s, p, bubble=None, reach=10):
    """Is the mouse on this note? Boxes and circles can be grabbed anywhere inside.
    bubble: the (x, y, w, h) of a text note, which depends on the font."""
    a, b = s["p0"], s.get("p1", s["p0"])
    if s["kind"] == "dot":
        return math.hypot(p[0] - a[0], p[1] - a[1]) <= DOT_R + reach
    if s["kind"] in ("line", "arrow"):
        return _near_line(p, a, b, reach)
    if s["kind"] == "text":
        if bubble is None:
            return False
        x, y, w, h = bubble
        return x <= p[0] <= x + w and y <= p[1] <= y + h or _near_line(p, a, (max(x, min(x + w, a[0])), y + h / 2), reach)
    l, t, r, btm = norm_rect(a, b)
    return l - reach <= p[0] <= r + reach and t - reach <= p[1] <= btm + reach


def move_shape(s, dx, dy, box):
    """A copy of the note, moved but kept whole inside the picture."""
    l, t, r, b = norm_rect(s["p0"], s.get("p1", s["p0"]))
    dx = max(box[0] - l, min(box[2] - r, dx))
    dy = max(box[1] - t, min(box[3] - b, dy))
    return dict(s, **{k: (s[k][0] + dx, s[k][1] + dy) for k in ("p0", "p1") if k in s})


def shape_bounds(s, margin=26):
    """A box around a shape, for repainting only what changed."""
    l, t, r, b = norm_rect(s["p0"], s.get("p1", s["p0"]))
    return int(l - margin), int(t - margin), int(r + margin), int(b + margin)
