# Interface rules

Digimo Toolbox is a small utility: open it, do one thing, close it. Every screen follows these rules. The values are variables at the top of `ui/style.css`; use the variables, never a new number.

## Size

| What | Value |
| --- | --- |
| Window when it opens | 780 × 560, can shrink to 400 × 440 |
| Text | 13 px. Hints 12 px, small labels 11 px, key figures 15 px, the running percentage 22 px. No other sizes. |
| Buttons, fields, tabs | 28 px high. Small choices inside a group 24 px, never less. |
| Space | 4, 8, 12 or 16 px |
| Corners | 6 px on controls, 8 px on groups |

## Layout

1. The toolbar holds the tabs. The open tab names the screen, so a screen has no big title.
2. Settings are rows: label on the left, control on the right. Related rows share one box with thin lines between them.
3. Shift has one action bar at the bottom. It never scrolls away, and the main button is on the right.
4. The other tools have controls on the left (264 px) and the result on the right.
   Stash is a plain list of rows under its profile buttons, because its details are the result.
   Folio has four places: whose details and how to save on the left, tools in a rail beside the page, pages down the right side, zoom below.
   Tools in the rail are an icon with one word. The first card on the left always shows the options of the chosen tool, so nothing covers the page.
   In Folio, **Save** changes the original and **Export** makes a new file. Export is the filled button, because it cannot lose anything.
   Pulse has three parts behind one switch. Cleaning always goes in the same order: search, tick, confirm, Trash. Nothing is ticked by itself and nothing is deleted for good.
5. One filled button per step. Everything else is outlined.
6. The Activity panel is closed until it is opened, or until something goes wrong.

## Look

- One accent color. It marks the main button, the chosen option and data that has arrived.
- Shadows only on things that float: the apps list and messages over a picture.
- Movement only when it shows progress. It stops when the computer asks for less motion. Screens and panels appear at once: macOS pauses animations behind other windows, so a fade-in can leave a screen blank.
- The logo is only scaled, never stretched or redrawn.

## Words

- The apps are called Shift, Snap, Hue, Morph, Folio, Stash, Depot, Hub and Pulse. Change a name in both `tools.py` and `ui/app.js`.
- Tabs, buttons, headings and switches are one word. The menu of the Digimo icon may use two.
- When one word is not enough, the full explanation goes in the tooltip (`title`).
- Messages about safety, errors and what happens to a file stay full sentences. Never shorten those until they are unclear.
- Every text exists in English and European Portuguese. Write the English in the code and add the Portuguese to `ui/pt.js`: Guardar, Eliminar, Ficheiro, Ecrã, Palavra-passe, never the Brazilian words.
- A name that a person typed or a file they chose gets `translate="no"`.
- Portuguese is longer: check a new screen in both languages at 780 and 400 pixels wide.
- Do not name keys that differ between Windows and Mac. Write "Ready to paste."

## Before a release

Check each tab in light and dark, at 780 × 560 and at the smallest size. Open `ui/index.html?demo` in a browser to see every screen with sample data.
