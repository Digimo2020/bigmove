"""The tools in the order they are shown. The tray and menu bar list them from here;
the window has the same list in ui/app.js (a test checks that the two agree)."""

# id, name, what it is for, Mac symbol, Windows symbol (Segoe MDL2 Assets)
TOOLS = [
    ("move", "Shift", "Files", "folder.badge.plus", "\uE8DE"),
    ("capture", "Snap", "Screen", "camera", "\uE722"),
    ("color", "Hue", "Colors", "paintpalette", "\uE790"),
    ("image", "Morph", "Pictures", "photo", "\uE8B9"),
    ("pdf", "Folio", "PDF", "doc.text", "\uEA90"),
    ("stash", "Stash", "Details", "person.text.rectangle", "\uE77B"),
    ("media", "Depot", "Media", "photo.on.rectangle", "\uE8B2"),
    ("links", "Hub", "Links", "link", "\uE71B"),
    ("pulse", "Pulse", "Computer", "waveform.path.ecg", "\uE9D9"),
]

# Who makes the app. Shown at the bottom of the same menus; a click opens the page in the browser.
MAKER = "Kazi Fahim"
# name, address, Mac symbol, Windows symbol
LINKS = [
    ("GitHub", "https://github.com/Digimo2020", "chevron.left.forwardslash.chevron.right", "\uE943"),
    ("LinkedIn", "https://www.linkedin.com/in/fahimdigital", "person.2", "\uE716"),
]
