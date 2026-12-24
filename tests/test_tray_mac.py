"""Tests for the Mac menu bar helpers that need no window. Run with:  python -m unittest discover tests"""
import os
import plistlib
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if sys.platform == "darwin":
    import bigmove
    import tray_mac


@unittest.skipUnless(sys.platform == "darwin", "Mac only")
class StartAtLoginTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = os.path.join(tmp.name, "LaunchAgents", "agent.plist")
        patcher = mock.patch.object(tray_mac, "agent_path", return_value=self.file)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_switching_on_and_off(self):
        with mock.patch.object(sys, "frozen", True, create=True), \
                mock.patch.object(sys, "executable", "/Applications/Digimo Toolbox.app/Contents/MacOS/Digimo Toolbox"):
            self.assertIs(tray_mac.starts_at_login(), False)        # off until the user switches it on
            tray_mac.start_at_login(True)
            self.assertIs(tray_mac.starts_at_login(), True)
            with open(self.file, "rb") as f:
                self.assertEqual(plistlib.load(f)["ProgramArguments"],
                                 ["/usr/bin/open", "-a", "/Applications/Digimo Toolbox.app", "--args", "--tray"])
            tray_mac.start_at_login(False)
            self.assertFalse(os.path.exists(self.file))
            tray_mac.start_at_login(False)                          # twice is fine

    def test_not_offered_when_run_from_source(self):
        self.assertIsNone(tray_mac.starts_at_login())
        tray_mac.start_at_login(True)
        self.assertFalse(os.path.exists(self.file))


@unittest.skipUnless(sys.platform == "darwin", "Mac only")
class MacApiTest(unittest.TestCase):
    def test_capture_explains_a_missing_permission(self):
        with mock.patch.object(tray_mac, "screen_allowed", return_value=False), \
                mock.patch.object(bigmove.capture, "capture_full_screen") as shot:
            r = bigmove.Api()._capture("full", show_after=False)
        shot.assert_not_called()
        self.assertIn("Screen Recording", r["error"])

    def test_picked_color_is_described_and_cancel_is_quiet(self):
        with mock.patch.object(bigmove.settings, "save"), \
                mock.patch.object(bigmove.capture, "copy_text", return_value=None):
            with mock.patch.object(tray_mac, "pick_color", return_value=(0, 198, 165)):
                self.assertEqual(bigmove.Api()._pick_color(show_after=False)["hex"].lower(), "#00c6a5")
            with mock.patch.object(tray_mac, "pick_color", return_value=None):
                self.assertEqual(bigmove.Api()._pick_color(show_after=False), {"cancelled": True})


if __name__ == "__main__":
    unittest.main()
