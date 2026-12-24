"""Two languages for what Python shows itself: the menus, small notes and the select-area screen.
The list is ui/pt.js; ui/lang.js follows the same rules for the window. The app itself is written in English."""
import json
import os
import re
import sys

import settings

LANGUAGES = ("en", "pt")
KIND = {"n": r"(\d[\d.,\s]*)", "s": r"(.+)", "t": r"(.+)"}
_now = None
_pt = None
_rules = []


def now():
    global _now
    if _now is None:
        saved = settings.load()["language"]
        _now = saved if saved in LANGUAGES else "en"
    return _now


def use(code):
    global _now
    _now = code if code in LANGUAGES else "en"
    return _now


def words():
    """English text -> Portuguese text."""
    global _pt
    if _pt is None:
        base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(base, "ui", "pt.js"), encoding="utf-8") as f:
            _pt = json.loads(f.read().split("window.PT = ", 1)[1].rstrip().rstrip(";"))
        for key in sorted((k for k in _pt if re.search(r"\{[nst]\}", k)), key=lambda k: -len(re.sub(r"\{.\}", "", k))):
            parts = re.split(r"\{([nst])\}", key)
            pattern = "".join(re.escape(p) if i % 2 == 0 else KIND[p] for i, p in enumerate(parts))
            _rules.append((re.compile(pattern, re.S), parts[1::2], _pt[key]))
    return _pt


def _find(text):
    if text in words():
        return _pt[text]
    for cut, glue in ((" · ", " · "), (r"(?<=[.…]) (?=[A-Z0-9])", " ")):
        parts = re.split(cut, text)
        done = [_find(p) for p in parts] if len(parts) > 1 else [None]
        if None not in done:
            return glue.join(done)
    for pattern, kinds, pt in _rules:
        m = pattern.fullmatch(text)
        if m:
            got = [(_find(v) or v) if k == "t" else v for k, v in zip(kinds, m.groups())]
            return re.sub(r"\{(\d)\}", lambda x: got[int(x.group(1))], pt)
    return None


def t(text):
    """The text in the chosen language. A text that has no Portuguese yet stays in English."""
    return (_find(text) or text) if now() == "pt" and text else text
