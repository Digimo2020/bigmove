"""Tests for the saved details. Run with:  python -m unittest discover tests"""
import os
import stat
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import bigmove
import stash


class StashTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = os.path.join(tmp.name, "new", "stash.json")
        patcher = mock.patch.object(stash, "path", return_value=self.file)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_starts_with_empty_rows_and_keeps_every_profile(self):
        first = stash.load()
        self.assertEqual([i["label"] for i in first["profiles"][0]["items"]], stash.STARTERS)
        self.assertFalse(os.path.exists(self.file))
        data = {"current": 1, "profiles": [{"name": "Ana", "items": [{"label": " Morada ", "value": "Rua A\nLisboa"}]}, {"name": "Rui", "items": []}]}
        stash.save(data)
        data["profiles"][0]["items"][0]["label"] = "Morada"
        self.assertEqual(stash.load(), data)
        stash.save(dict(data, current=9))
        self.assertEqual(stash.load()["current"], 0)

    def test_details_from_the_version_without_profiles_are_kept(self):
        os.makedirs(os.path.dirname(self.file))
        with open(self.file, "w") as f:
            f.write('[{"label": "Phone", "value": "1"}]')
        self.assertEqual(stash.load(), {"current": 0, "profiles": [{"name": "Main", "items": [{"label": "Phone", "value": "1"}]}]})

    def test_nonsense_is_never_saved(self):
        for bad in ({}, {"profiles": []}, {"profiles": [1]}, None):
            with self.assertRaises(ValueError):
                stash.save(bad)
        self.assertFalse(os.path.exists(self.file))

    @unittest.skipIf(sys.platform == "win32", "Windows keeps the folder private instead")
    def test_only_this_user_can_read_it(self):
        stash.save({"profiles": [{"name": "A", "items": []}]})
        self.assertEqual(stat.S_IMODE(os.stat(self.file).st_mode), 0o600)

    def test_a_damaged_file_is_never_written_over(self):
        os.makedirs(os.path.dirname(self.file))
        with open(self.file, "w") as f:
            f.write("{broken")
        api = bigmove.Api()
        self.assertIn("error", api.stash_load())
        self.assertIn("error", api.stash_save({"profiles": [{"name": "A", "items": []}]}))
        with open(self.file) as f:
            self.assertEqual(f.read(), "{broken")


if __name__ == "__main__":
    unittest.main()
