"""Stash: the details a user keeps to fill in forms with (name, phone, address, e-mail...), in one
or more profiles: one for each person or company.

One JSON file on this computer, next to the settings, readable only by this user. Nothing is sent
anywhere. It is plain text, so it is not a place for passwords.
"""
import json
import os

import lang
import settings

# Shown empty in a new profile. ui/app.js knows these names and finds the matching boxes of a form.
STARTERS = ["Name", "First name", "Last name", "Birthday", "Phone", "Email", "Address", "Postcode", "City",
            "Country", "Company", "Tax number", "Website", "Blog"]
MAX_PROFILES, MAX_ITEMS, MAX_TEXT = 100, 200, 5000


def path():
    return os.path.join(settings.folder(), "stash.json")


def _items(rows):
    return [{"label": str(i.get("label", ""))[:100].strip(), "value": str(i.get("value", ""))[:MAX_TEXT]}
            for i in rows[:MAX_ITEMS]]


def _clean(data):
    if isinstance(data, list):                       # version 1.1.7 had one list and no profiles
        data = {"profiles": [{"name": "Main", "items": data}]}
    profiles = [{"name": str(p.get("name", ""))[:60].strip(), "items": _items(p["items"])}
                for p in data["profiles"][:MAX_PROFILES]]
    if not profiles:
        raise ValueError("no profiles")
    current = data.get("current", 0)
    return {"current": current if isinstance(current, int) and 0 <= current < len(profiles) else 0, "profiles": profiles}


def load(file=None):
    """{"current": number, "profiles": [{"name", "items": [{"label", "value"}, ...]}, ...]}.
    Raises OSError or ValueError when the file is there but cannot be read, so that it is never
    mistaken for empty and written over."""
    try:
        with open(file or path(), encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        data = {"profiles": [{"name": lang.t("Main"), "items": [{"label": lang.t(name), "value": ""} for name in STARTERS]}]}
    try:
        return _clean(data)
    except (KeyError, TypeError, AttributeError):
        raise ValueError("not a list of profiles")


def save(data, file=None):
    """Keep everything. Written to a new file first, then swapped in, so a crash never leaves
    half a file. Refuses to replace a file it cannot read."""
    file = file or path()
    load(file)
    try:
        data = _clean(data)
    except (KeyError, TypeError, AttributeError):
        raise ValueError("not a list of profiles")
    os.makedirs(os.path.dirname(file), exist_ok=True)
    tmp = file + ".new"
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, file)
    return data
