"""Hub: the links a user opens often (documents, websites), sorted in folders.

One JSON file on this computer, next to the settings, readable only by this user. Nothing is sent
anywhere; a click opens the address in the normal browser.
"""
import json
import os
from urllib.parse import urlsplit

import settings

MAX_LINKS = 5000


def path():
    return os.path.join(settings.folder(), "links.json")


def address(text):
    """A complete web or mail address, or ValueError. "docs.google.com/x" gets https:// in front.
    Other kinds (file:, javascript:, programs) are refused: a click must only open a page."""
    text = str(text).strip()
    if not text or any(c.isspace() or ord(c) < 32 for c in text):
        raise ValueError("That is not a complete link. Copy it from the address bar of your browser.")
    low = text.lower()
    if low.startswith("mailto:") and "@" in text:
        return text
    if "://" not in text:
        text = "https://" + text
    try:
        parts = urlsplit(text)
        good = parts.scheme.lower() in ("http", "https") and parts.hostname and (
            "." in parts.hostname or ":" in parts.hostname or parts.hostname == "localhost") and (parts.port or True)
    except ValueError:
        good = False
    if not good:
        raise ValueError("Only web links (https://…) and e-mail links (mailto:…) work here.")
    return text


def _clean(rows):
    return [{"name": str(r.get("name", ""))[:200].strip() or r["url"], "url": address(r["url"]),
             "folder": str(r.get("folder", ""))[:60].strip()} for r in rows[:MAX_LINKS]]


def load(file=None):
    """[{"name", "url", "folder"}, ...]. Raises OSError or ValueError when the file is there but
    cannot be read, so that it is never mistaken for empty and written over."""
    try:
        with open(file or path(), encoding="utf-8") as f:
            return _clean(json.load(f)["links"])
    except FileNotFoundError:
        return []
    except (KeyError, TypeError, AttributeError):
        raise ValueError("not a list of links")


def save(rows, file=None):
    """Keep all links. Written to a new file first, then swapped in, so a crash never leaves half a
    file. Refuses to replace a file it cannot read. Returns the links as they were kept."""
    file = file or path()
    rows = _clean(rows)
    try:
        load(file)
    except ValueError:
        raise OSError("the saved links cannot be read, so they were left as they are: " + file)
    os.makedirs(os.path.dirname(file), exist_ok=True)
    tmp = file + ".new"
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        json.dump({"links": rows}, f, indent=2, ensure_ascii=False)
    os.replace(tmp, file)
    return rows
