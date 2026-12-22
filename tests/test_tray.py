"""Tests for the tray helpers that need no window. Run with:  python -m unittest discover tests"""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tray


class StartupCommandTest(unittest.TestCase):
    def test_built_app_starts_itself_in_the_tray(self):
        with mock.patch.object(sys, "frozen", True, create=True), \
                mock.patch.object(sys, "executable", r"C:\Apps\Digimo Toolbox.exe"):
            self.assertEqual(tray.startup_command("ignored.py"), r'"C:\Apps\Digimo Toolbox.exe" --tray')

    def test_source_run_starts_the_script_in_the_tray(self):
        cmd = tray.startup_command("bigmove.py")
        self.assertTrue(cmd.endswith('bigmove.py" --tray'), cmd)
        self.assertIn(os.path.abspath("bigmove.py"), cmd)


if __name__ == "__main__":
    unittest.main()
