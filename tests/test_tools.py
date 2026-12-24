"""The list of tools in the menus must match the tabs in the window."""
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import tools


class ToolsTest(unittest.TestCase):
    def test_menus_and_tabs_agree(self):
        with open(os.path.join(ROOT, "ui", "app.js"), encoding="utf-8") as f:
            shown = re.findall(r'\{ id: "(\w+)", name: "(\w+)", what: "(\w+)"', f.read())
        self.assertEqual(shown, [t[:3] for t in tools.TOOLS])


if __name__ == "__main__":
    unittest.main()
