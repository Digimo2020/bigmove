"""Tests for Hub, the saved links. Run with:  python -m unittest discover tests"""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import bigmove
import links


class LinksTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = os.path.join(tmp.name, "sub", "links.json")

    def test_addresses(self):
        for given, kept in ((" docs.google.com/a?b=1#c ", "https://docs.google.com/a?b=1#c"), ("http://localhost:3000", "http://localhost:3000"),
                            ("HTTPS://Example.com", "HTTPS://Example.com"), ("mailto:ana@example.com", "mailto:ana@example.com")):
            self.assertEqual(links.address(given), kept)
        for bad in ("", "hello", "two words.com", "javascript:alert(1)", "javascript://x.com/%0aalert(1)", "file:///etc/hosts",
                    "file://server.com/a.exe", "ms-settings:display", "https://", "https://a.com:port", "https://[", "mailto:x"):
            with self.assertRaises(ValueError, msg=bad):
                links.address(bad)

    def test_saved_and_read_back(self):
        self.assertEqual(links.load(self.file), [])
        links.save([{"name": " Contas ", "url": "drive.google.com/x", "folder": "Finanças"}, {"url": "example.com"}], self.file)
        self.assertEqual(links.load(self.file), [{"name": "Contas", "url": "https://drive.google.com/x", "folder": "Finanças"},
                                                 {"name": "example.com", "url": "https://example.com", "folder": ""}])

    def test_unreadable_file_is_never_replaced(self):
        os.makedirs(os.path.dirname(self.file))
        for text in ("{broken", "[]", '{"links": [1]}'):
            with open(self.file, "w") as f:
                f.write(text)
            with self.assertRaises(OSError):
                links.save([], self.file)
            with open(self.file) as f:
                self.assertEqual(f.read(), text)

    def test_window_calls(self):
        api = bigmove.Api()
        with mock.patch.object(links, "path", return_value=self.file), mock.patch.object(bigmove.webbrowser, "open") as browser:
            self.assertEqual(api.links_save([{"name": "A", "url": "example.com"}])["links"][0]["url"], "https://example.com")
            self.assertEqual(len(api.links_load()["links"]), 1)
            self.assertIn("Only web links", api.links_save([{"name": "B", "url": "file:///x"}])["error"])
            self.assertEqual(len(api.links_load()["links"]), 1)
            self.assertIsNone(api.link_open("https://example.com"))
            self.assertTrue(api.link_open("file:///Applications"))
        browser.assert_called_once_with("https://example.com")


if __name__ == "__main__":
    unittest.main()
