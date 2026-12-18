# BigMove

A small app for copying or moving big files and folders, to another drive or within the same drive, on **Windows and Mac**. While it works you see the transfer live: files flying from drive to drive, a big percentage ring, how much has been sent, file count, speed, time left, a speed graph, the file being sent right now, and an Activity panel listing every file as it arrives.

## Safety
- Checks free space before it starts, and refuses to copy a folder into itself.
- **Move on the same drive** is instant (a rename; nothing is copied).
- **Move to another drive** copies everything, checks each file's size, and deletes the originals **only after every file arrived**. If anything fails, the originals are kept.
- Half-copied files are written as `*.bigmove-part` and renamed only when complete, so **Cancel** never leaves a broken file behind.
- Name already there? Choose **Keep both** (adds " (2)"), **Replace** or **Skip**.

## Windows
Needs Python 3.9+ from python.org (tick "Add to PATH") and the Edge WebView2 runtime, which Windows 10/11 already has.
- Run it: double-click **`Start BigMove (Windows).bat`** (the first run installs what it needs).
- Make one `BigMove.exe` to copy to other PCs: double-click **`Build BigMove.exe (Windows).bat`** → `dist\BigMove.exe`.

## Mac
- Run it: double-click **`Start BigMove (Mac).command`** (the first run installs what it needs).
- Make `BigMove.app`: run `./build-mac-app.sh` → `dist/BigMove.app`, then drag it into Applications.

## Files
| File | What it is |
|---|---|
| `engine.py` | The copying and moving (no window code) |
| `bigmove.py` | Opens the window and connects it to the engine |
| `ui/` | The window: `index.html`, `style.css`, `app.js` |
| `ui/demo.js` | A fake transfer for previewing the look in a browser (`ui/index.html?demo`); the app never uses it |

Run from a terminal: `pip install -r requirements.txt`, then `python bigmove.py`.
