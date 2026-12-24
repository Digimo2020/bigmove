"""Tests for signing in with Digimo Mail. A made-up server and key store. Run with:  python -m unittest discover tests"""
import json
import os
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import account
import bigmove
import keyring.errors


class Server(BaseHTTPRequestHandler):
    answers, heard = {}, []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.heard.append((self.path, body, self.headers.get("Authorization")))
        code, out = self.answers.get(self.path, (404, "<html>"))
        self.send_response(code)
        if code == 302:
            self.send_header("Location", out)
        self.end_headers()
        self.wfile.write((out if isinstance(out, str) else json.dumps(out)).encode())

    def log_message(self, *_):
        pass


class AccountTest(unittest.TestCase):
    def setUp(self):
        Server.answers, Server.heard = {}, []
        srv = HTTPServer(("127.0.0.1", 0), Server)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.url = "http://127.0.0.1:%d" % srv.server_port
        self.kept = {}

        def drop(s, u):
            if (s, u) not in self.kept:
                raise keyring.errors.PasswordDeleteError()
            del self.kept[s, u]
        for target, value in ((account, {"SERVER": self.url}),):
            p = mock.patch.multiple(target, **value)
            p.start()
            self.addCleanup(p.stop)
        for name, fn in (("get_password", lambda s, u: self.kept.get((s, u))), ("delete_password", drop),
                         ("set_password", lambda s, u, v: self.kept.__setitem__((s, u), v))):
            p = mock.patch.object(account.keyring, name, fn)
            p.start()
            self.addCleanup(p.stop)
        Server.answers["/api/toolbox/connect"] = (200, {"code": "KXMP-4732", "secret": "s3", "url": self.url + "/connect/KXMP-4732"})

    def test_sign_in_and_out(self):
        api = bigmove.Api()
        with mock.patch.object(account.webbrowser, "open") as opened:
            self.assertEqual(api.account_sign_in(), {"code": "KXMP-4732", "error": None})
        opened.assert_called_once_with(self.url + "/connect/KXMP-4732")
        Server.answers["/api/toolbox/connect/token"] = (200, {"state": "waiting"})
        self.assertEqual(api.account_check()["state"], "waiting")
        Server.answers["/api/toolbox/connect/token"] = (200, {"state": "connected", "token": "dtb_x", "name": "Ana"})
        self.assertEqual(api.account_check(), {"state": "connected", "error": None})
        self.assertEqual(api.account_state(), {"name": "Ana", "token": "dtb_x", "server": self.url})
        Server.answers["/api/toolbox/sign-out"] = (200, {"success": True})
        self.assertTrue(api.account_sign_out())
        self.assertEqual(Server.heard[-1], ("/api/toolbox/sign-out", {}, "Bearer dtb_x"))
        self.assertIsNone(api.account_state())
        self.assertTrue(api.account_sign_out())       # twice is fine

    def test_refused_and_no_answer(self):
        api = bigmove.Api()
        self.assertEqual(api.account_check()["state"], "gone")          # nothing started
        with mock.patch.object(account.webbrowser, "open") as opened:
            for answer in ((404, "<html>"), (200, "<html>"), (302, "http://127.0.0.1:1/"), (429, {"error": "Too many tries."}),
                           (200, {"code": "A", "secret": "b", "url": "https://evil.example/connect/A"})):
                Server.answers["/api/toolbox/connect"] = answer
                r = api.account_sign_in()
                self.assertTrue(r["error"], answer)
                self.assertIsNone(r["code"])
            opened.assert_not_called()
            Server.answers["/api/toolbox/connect"] = (404, {"error": "API route not found"})     # Digimo Mail before the update
            self.assertEqual(api.account_sign_in()["error"], account.TOO_OLD)
            with mock.patch.object(account, "SERVER", "http://127.0.0.1:1"):
                self.assertEqual(api.account_sign_in()["error"], account.NO_ANSWER)

    def test_a_locked_key_store_leaves_nothing_connected(self):
        api = bigmove.Api()
        with mock.patch.object(account.webbrowser, "open"):
            api.account_sign_in()
        Server.answers["/api/toolbox/connect/token"] = (200, {"state": "connected", "token": "dtb_y", "name": "Ana"})
        Server.answers["/api/toolbox/sign-out"] = (200, {})

        def locked(*_):
            raise keyring.errors.KeyringLocked()
        with mock.patch.object(account.keyring, "set_password", locked):
            self.assertEqual(api.account_check(), {"state": "error", "error": account.NO_KEEP})
        self.assertEqual(Server.heard[-1][2], "Bearer dtb_y")
        self.assertIsNone(api.account_state())


if __name__ == "__main__":
    unittest.main()
