"""Colour maths for the Color picker: formats, nearest colour name, matching colours,
and how readable text is on the colour. Plain Python, no window code.
"""
import colorsys
import math
import re

# The 140 standard web colour names (CSS), used for "nearest name".
NAMES = {
    "AliceBlue": "F0F8FF", "AntiqueWhite": "FAEBD7", "Aqua": "00FFFF", "Aquamarine": "7FFFD4",
    "Azure": "F0FFFF", "Beige": "F5F5DC", "Bisque": "FFE4C4", "Black": "000000",
    "BlanchedAlmond": "FFEBCD", "Blue": "0000FF", "BlueViolet": "8A2BE2", "Brown": "A52A2A",
    "BurlyWood": "DEB887", "CadetBlue": "5F9EA0", "Chartreuse": "7FFF00", "Chocolate": "D2691E",
    "Coral": "FF7F50", "CornflowerBlue": "6495ED", "Cornsilk": "FFF8DC", "Crimson": "DC143C",
    "DarkBlue": "00008B", "DarkCyan": "008B8B", "DarkGoldenRod": "B8860B", "DarkGray": "A9A9A9",
    "DarkGreen": "006400", "DarkKhaki": "BDB76B", "DarkMagenta": "8B008B", "DarkOliveGreen": "556B2F",
    "DarkOrange": "FF8C00", "DarkOrchid": "9932CC", "DarkRed": "8B0000", "DarkSalmon": "E9967A",
    "DarkSeaGreen": "8FBC8F", "DarkSlateBlue": "483D8B", "DarkSlateGray": "2F4F4F",
    "DarkTurquoise": "00CED1", "DarkViolet": "9400D3", "DeepPink": "FF1493", "DeepSkyBlue": "00BFFF",
    "DimGray": "696969", "DodgerBlue": "1E90FF", "FireBrick": "B22222", "FloralWhite": "FFFAF0",
    "ForestGreen": "228B22", "Fuchsia": "FF00FF", "Gainsboro": "DCDCDC", "GhostWhite": "F8F8FF",
    "Gold": "FFD700", "GoldenRod": "DAA520", "Gray": "808080", "Green": "008000",
    "GreenYellow": "ADFF2F", "HoneyDew": "F0FFF0", "HotPink": "FF69B4", "IndianRed": "CD5C5C",
    "Indigo": "4B0082", "Ivory": "FFFFF0", "Khaki": "F0E68C", "Lavender": "E6E6FA",
    "LavenderBlush": "FFF0F5", "LawnGreen": "7CFC00", "LemonChiffon": "FFFACD", "LightBlue": "ADD8E6",
    "LightCoral": "F08080", "LightCyan": "E0FFFF", "LightGoldenRodYellow": "FAFAD2",
    "LightGray": "D3D3D3", "LightGreen": "90EE90", "LightPink": "FFB6C1", "LightSalmon": "FFA07A",
    "LightSeaGreen": "20B2AA", "LightSkyBlue": "87CEFA", "LightSlateGray": "778899",
    "LightSteelBlue": "B0C4DE", "LightYellow": "FFFFE0", "Lime": "00FF00", "LimeGreen": "32CD32",
    "Linen": "FAF0E6", "Maroon": "800000", "MediumAquaMarine": "66CDAA", "MediumBlue": "0000CD",
    "MediumOrchid": "BA55D3", "MediumPurple": "9370DB", "MediumSeaGreen": "3CB371",
    "MediumSlateBlue": "7B68EE", "MediumSpringGreen": "00FA9A", "MediumTurquoise": "48D1CC",
    "MediumVioletRed": "C71585", "MidnightBlue": "191970", "MintCream": "F5FFFA",
    "MistyRose": "FFE4E1", "Moccasin": "FFE4B5", "NavajoWhite": "FFDEAD", "Navy": "000080",
    "OldLace": "FDF5E6", "Olive": "808000", "OliveDrab": "6B8E23", "Orange": "FFA500",
    "OrangeRed": "FF4500", "Orchid": "DA70D6", "PaleGoldenRod": "EEE8AA", "PaleGreen": "98FB98",
    "PaleTurquoise": "AFEEEE", "PaleVioletRed": "DB7093", "PapayaWhip": "FFEFD5",
    "PeachPuff": "FFDAB9", "Peru": "CD853F", "Pink": "FFC0CB", "Plum": "DDA0DD",
    "PowderBlue": "B0E0E6", "Purple": "800080", "RebeccaPurple": "663399", "Red": "FF0000",
    "RosyBrown": "BC8F8F", "RoyalBlue": "4169E1", "SaddleBrown": "8B4513", "Salmon": "FA8072",
    "SandyBrown": "F4A460", "SeaGreen": "2E8B57", "SeaShell": "FFF5EE", "Sienna": "A0522D",
    "Silver": "C0C0C0", "SkyBlue": "87CEEB", "SlateBlue": "6A5ACD", "SlateGray": "708090",
    "Snow": "FFFAFA", "SpringGreen": "00FF7F", "SteelBlue": "4682B4", "Tan": "D2B48C",
    "Teal": "008080", "Thistle": "D8BFD8", "Tomato": "FF6347", "Turquoise": "40E0D0",
    "Violet": "EE82EE", "Wheat": "F5DEB3", "White": "FFFFFF", "WhiteSmoke": "F5F5F5",
    "Yellow": "FFFF00", "YellowGreen": "9ACD32",
}


def parse(text):
    """'#0B8F7F', '0b8f7f', '#abc', 'rgb(11, 143, 127)' or '11 143 127' -> (r, g, b), else None."""
    t = str(text).strip()
    m = re.fullmatch(r"#?([0-9a-fA-F]{6}|[0-9a-fA-F]{3})", t)
    if m:
        h = m.group(1)
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    nums = re.findall(r"\d+(?:\.\d+)?", t)
    if len(nums) == 3 and re.fullmatch(r"(rgb)?\s*\(?\s*[\d.\s,]+\)?", t, re.I):
        rgb = tuple(int(round(float(n))) for n in nums)
        if all(0 <= v <= 255 for v in rgb):
            return rgb
    for name, h in NAMES.items():
        if t.lower() == name.lower():
            return parse(h)
    return None


def to_hex(rgb):
    return "#%02X%02X%02X" % tuple(rgb)


def to_hsl(rgb):
    r, g, b = (v / 255 for v in rgb)
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    return round(h * 360) % 360, round(s * 100), round(l * 100)


def from_hsl(h, s, l):
    r, g, b = colorsys.hls_to_rgb((h % 360) / 360, max(0, min(1, l / 100)), max(0, min(1, s / 100)))
    return tuple(int(round(v * 255)) for v in (r, g, b))


def to_hsv(rgb):
    h, s, v = colorsys.rgb_to_hsv(*(c / 255 for c in rgb))
    return round(h * 360) % 360, round(s * 100), round(v * 100)


def to_cmyk(rgb):
    r, g, b = (v / 255 for v in rgb)
    k = 1 - max(r, g, b)
    if k >= 1:
        return 0, 0, 0, 100
    return tuple(round(x * 100) for x in ((1 - r - k) / (1 - k), (1 - g - k) / (1 - k), (1 - b - k) / (1 - k), k))


def _lin(c):
    c /= 255
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def luminance(rgb):
    r, g, b = (_lin(v) for v in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    """WCAG contrast ratio, 1 to 21. 4.5 or more is good for normal text."""
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def _lab(rgb):
    r, g, b = (_lin(v) for v in rgb)
    x = (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047
    y = 0.2126 * r + 0.7152 * g + 0.0722 * b
    z = (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883
    f = lambda t: t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116   # noqa: E731
    fx, fy, fz = f(x), f(y), f(z)
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def nearest_name(rgb):
    """The closest web colour name, as the eye sees it. Returns (name, exact)."""
    lab = _lab(rgb)
    best = min(NAMES.items(), key=lambda kv: math.dist(lab, _lab(parse(kv[1]))))
    return best[0], parse(best[1]) == tuple(rgb)


def spaced(name):
    """'DarkSlateGray' -> 'Dark slate gray'."""
    words = re.findall(r"[A-Z][a-z]*", name)
    return " ".join([words[0]] + [w.lower() for w in words[1:]]) if words else name


def matches(rgb):
    """Colours that go with this one, each as a list of hex values."""
    h, s, l = to_hsl(rgb)
    hx = lambda hh, ss=s, ll=l: to_hex(from_hsl(hh, ss, ll))   # noqa: E731
    return {
        "complementary": [to_hex(rgb), hx(h + 180)],
        "analogous": [hx(h - 30), to_hex(rgb), hx(h + 30)],
        "triadic": [to_hex(rgb), hx(h + 120), hx(h + 240)],
        "split": [to_hex(rgb), hx(h + 150), hx(h + 210)],
        "shades": [hx(h, s, max(0, min(100, x))) for x in (l + 30, l + 20, l + 10, l, l - 10, l - 20, l - 30)],
    }


def describe(rgb):
    """Everything the Color picker tab shows for one colour."""
    rgb = tuple(int(v) for v in rgb)
    h, s, l = to_hsl(rgb)
    hv = to_hsv(rgb)
    c, m, y, k = to_cmyk(rgb)
    name, exact = nearest_name(rgb)
    on_white, on_black = contrast(rgb, (255, 255, 255)), contrast(rgb, (0, 0, 0))
    return {
        "hex": to_hex(rgb),
        "rgb": list(rgb),
        "formats": [
            {"label": "HEX", "value": to_hex(rgb)},
            {"label": "RGB", "value": "rgb(%d, %d, %d)" % rgb},
            {"label": "HSL", "value": "hsl(%d, %d%%, %d%%)" % (h, s, l)},
            {"label": "HSV", "value": "hsv(%d, %d%%, %d%%)" % hv},
            {"label": "CMYK", "value": "cmyk(%d%%, %d%%, %d%%, %d%%)" % (c, m, y, k)},
        ],
        "name": spaced(name),
        "name_exact": exact,
        "text_color": "#000000" if on_black >= on_white else "#FFFFFF",
        "contrast_white": round(on_white, 2),
        "contrast_black": round(on_black, 2),
        "matches": matches(rgb),
    }
