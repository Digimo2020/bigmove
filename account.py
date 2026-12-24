"""Signing in with a Digimo Mail account, for the team chat.

The app never sees a password. It asks Digimo Mail for a short code and opens the browser; the person
signs in there and says yes. The app then gets its own token, which opens the team chat and nothing
else. The token is kept in the Mac Keychain or the Windows Credential Manager, never in a file.
"""
import json
import os
import platform
import ssl
import urllib.error
import urllib.request
import webbrowser

import certifi
import keyring

SERVER = os.environ.get("DIGIMO_MAIL_URL", "https://mail.digimo.pt").rstrip("/")   # the variable is for testing
KEEP = ("Digimo Toolbox", "Digimo Mail " + SERVER)
NO_ANSWER = "Digimo Mail does not answer. Check your internet connection and try again."
TOO_OLD = "The chat is not switched on in Digimo Mail yet. Ask your administrator."
NO_KEEP = "This computer did not let the app keep your sign-in safely. Unlock the Keychain or Credential Manager and try again."


class Refused(Exception):
    """Digimo Mail answered no. `code` is the HTTP status, the text is for the person."""
    def __init__(self, code, text):
        super().__init__(text)
        self.code = code


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A token is only ever sent to SERVER itself."""
    def redirect_request(self, *_):
        return None


def _opener():
    ctx = ssl.create_default_context()
    ctx.load_verify_locations(certifi.where())      # a packed Mac app does not find the system's list by itself
    return urllib.request.build_opener(_NoRedirect, urllib.request.HTTPSHandler(context=ctx))


def call(path, body=None, token=None):
    """One question to Digimo Mail. Returns the answer, or raises Refused or OSError."""
    req = urllib.request.Request(SERVER + path, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", "User-Agent": "DigimoToolbox"})
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with _opener().open(req, timeout=20) as r:
            raw = r.read(1_000_000)
    except urllib.error.HTTPError as e:
        try:
            text = json.loads(e.read(100_000)).get("error")
        except (ValueError, AttributeError, OSError):
            text = None
        raise Refused(e.code, text or NO_ANSWER) from None
    try:
        return json.loads(raw)
    except ValueError:
        # an older Digimo Mail answers unknown addresses with its web page
        raise Refused(404, TOO_OLD) from None


def computer():
    return (platform.node().split(".")[0].replace("-", " ") or "Computer")[:60]


def saved():
    """{"token", "name"} of the signed-in person, or None."""
    try:
        d = json.loads(keyring.get_password(*KEEP) or "null")
    except (keyring.errors.KeyringError, ValueError):
        return None
    return d if isinstance(d, dict) and isinstance(d.get("token"), str) else None


def forget():
    try:
        keyring.delete_password(*KEEP)
    except keyring.errors.KeyringError:
        pass


class SignIn:
    """One try to sign in: a code on the screen, a yes in the browser."""
    def __init__(self):
        try:
            d = call("/api/toolbox/connect", {"name": computer()})
        except Refused as e:
            raise Refused(e.code, TOO_OLD if e.code == 404 else str(e)) from None
        self.code, self.secret = str(d["code"]), str(d["secret"])
        self.url = str(d["url"])
        if not self.url.startswith(SERVER + "/connect/"):     # never open an address the server made up
            raise Refused(0, NO_ANSWER)

    def open_browser(self):
        webbrowser.open(self.url)

    def check(self):
        """"waiting", "denied", "gone" or "connected" (then the token is kept)."""
        d = call("/api/toolbox/connect/token", {"secret": self.secret})
        if d.get("state") != "connected":
            return d.get("state") if d.get("state") in ("waiting", "denied") else "gone"
        try:
            keyring.set_password(*KEEP, json.dumps({"token": d["token"], "name": d.get("name") or ""}))
        except keyring.errors.KeyringError:
            try:
                call("/api/toolbox/sign-out", {}, d["token"])     # not left connected without anybody holding it
            except (Refused, OSError):
                pass
            raise Refused(0, NO_KEEP) from None
        return "connected"


def sign_out():
    """Forget the sign-in here and on the server. False when the server did not hear it."""
    d = saved()
    forget()
    if not d:
        return True
    try:
        call("/api/toolbox/sign-out", {}, d["token"])
    except (Refused, OSError):
        return False
    return True
