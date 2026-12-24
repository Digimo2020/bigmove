import glob
import os
import re
import sys
import tempfile
import unittest
from html.parser import HTMLParser

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import annotate  # noqa: E402
import lang      # noqa: E402
import settings  # noqa: E402
import tools     # noqa: E402

# the same in both languages: names, file types and signs
SAME = {"Digimo Toolbox", "PDF", "PNG", "JPG", "WebP", "https://", "PT", "EN", "Português", "English", "0 B"} | {t[1] for t in tools.TOOLS}


class Texts(HTMLParser):
    def __init__(self):
        super().__init__()
        self.found, self.quiet = set(), 0

    def handle_starttag(self, tag, attrs):
        self.quiet += tag in ("script", "style")
        self.found |= {v for k, v in attrs if k in ("title", "placeholder", "aria-label") and v}

    def handle_endtag(self, tag):
        self.quiet -= tag in ("script", "style")

    def handle_data(self, data):
        if not self.quiet:
            self.found.add(data.strip())


class LangTest(unittest.TestCase):
    def setUp(self):
        lang.use("pt")

    def tearDown(self):
        lang.use("en")

    def missing(self, texts):
        return sorted(t for t in texts if re.search("[A-Za-z]{2}", t) and t not in SAME and lang._find(t) is None)

    def test_every_text_on_the_screens_has_portuguese(self):
        p = Texts()
        with open(os.path.join(ROOT, "ui", "index.html"), encoding="utf-8") as f:
            p.feed(f.read())
        self.assertEqual(self.missing(p.found), [])

    def test_every_error_message_has_portuguese(self):
        inner = ("clone not allowed", "not a list of links", "no profiles", "not a list of profiles")   # never shown
        texts = set()
        for file in glob.glob(os.path.join(ROOT, "[a-z]*.py")):
            with open(file, encoding="utf-8") as f:
                code = f.read()
            for m in re.finditer(r'(?:raise \w+\(|"error": |^        return )"([^"\n]{12,})"(?=[)}\n ])', code, re.M):
                texts.add(m.group(1))
        texts = {re.sub(r"%[sd]|(?<=: )$", "7", t) for t in texts if " " in t and not t.startswith(("macOS does not", *inner))}
        self.assertGreater(len(texts), 50)
        self.assertEqual(self.missing(texts), [])

    def test_menus_and_note_tools_have_portuguese(self):
        texts = {t[2] for t in tools.TOOLS} | {label for _, label in annotate.TOOLS} | {name for name, _ in annotate.PALETTE}
        for file in ("tray.py", "tray_mac.py"):
            with open(os.path.join(ROOT, file), encoding="utf-8") as f:
                texts |= set(re.findall(r'(?:item|heading)\("([^"]+)"', f.read()))
        self.assertEqual(self.missing(texts), [])

    def test_values_are_put_back(self):
        self.assertEqual(lang.t("3 files"), "3 ficheiros")
        self.assertEqual(lang.t("Saved a.b.pdf and copied. Ready to paste."), "a.b.pdf guardado e copiado. Pronto a colar.")
        self.assertEqual(lang.t("Could not save: The PDF is closed."), "Não foi possível guardar: O PDF está fechado.")
        self.assertEqual(lang.t("2 files moved. 1 file could not be moved and is still in the original place, untouched."),
                         "2 ficheiros movidos. 1 ficheiro não foi movido e continua no lugar original, sem alterações.")
        self.assertEqual(lang.t("Something new"), "Something new")
        lang.use("en")
        self.assertEqual(lang.t("3 files"), "3 files")

    def test_portuguese_of_portugal(self):
        brazil = r"\b(arquivos?|tela|usuári\w+|você|salv\w+|delet(ar|ad\w+)|celular|senha|mouse|baixar|gerenci\w+|equipe)\b"
        self.assertEqual([v for v in lang.words().values() if re.search(brazil, v, re.I)], [])

    def test_choice_is_kept(self):
        with tempfile.TemporaryDirectory() as d:
            file = os.path.join(d, "settings.json")
            self.assertIsNone(settings.load(file)["language"])
            settings.save({"language": "pt"}, file)
            self.assertEqual(settings.load(file)["language"], "pt")


if __name__ == "__main__":
    unittest.main()
