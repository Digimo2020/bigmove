<img src="brand/digimo-toolbox-logo.svg" alt="Digimo Toolbox" height="72">

# Digimo Toolbox

[![Test and build](https://github.com/Digimo2020/digimo-toolbox/actions/workflows/build.yml/badge.svg)](https://github.com/Digimo2020/digimo-toolbox/actions/workflows/build.yml)

**Nine small tools for everyday work on Windows and Mac: move files, take screen pictures, pick colors, change pictures, work on PDFs, fill in forms, keep media and links together, and check the computer.**

### ⬇ [Download for Windows (DigimoToolbox-1.1.9.exe)](https://github.com/Digimo2020/digimo-toolbox/releases/download/v1.1.9/DigimoToolbox-1.1.9.exe) &nbsp;·&nbsp; ⬇ [Download for Mac (DigimoToolbox-Mac-1.1.9.zip)](https://github.com/Digimo2020/digimo-toolbox/releases/download/v1.1.9/DigimoToolbox-Mac-1.1.9.zip)

| App | What it does | Helpful for |
|---|---|---|
| **Shift** | Copy or move big files and folders | External drives, backups, photos and video |
| **Snap** | Take a picture of the screen | Support, training, reporting a problem |
| **Hue** | Pick a color on the screen | Design, web and marketing |
| **Morph** | Crop, resize or convert pictures | Websites, shops, social media |
| **Folio** | Write in a PDF, fill in forms, highlight, sign, remove or separate pages, make it smaller | Office, sales, accounts |
| **Stash** | Keep your name, phone, address and other details, ready to put in a PDF | Filling in forms for several people or companies |
| **Depot** (version 1.1.10) | Keep pictures, videos and sound in one place | Marketing, social media, anyone with files in many folders |
| **Hub** (version 1.1.10) | Keep links to documents and websites, sorted in folders | Everyone, for example accounts and marketing |
| **Pulse** (version 1.2.1) | See what is in the computer, check the drives, clean up old files | Anyone with a slow or full computer, and support |
| **Chat** (version 1.1.11) | The team chat of Digimo Mail, inside the app | The Digimo team |

**New here? Read the [team guide](user-docs/GUIDE.md).** It explains every tool step by step.

There are no accounts, and the app does not send anything over the internet. Your files and details stay on your computer.

![Digimo Toolbox copying a folder to another drive](docs/transfer-dark.png)

## Download

These links give the newest version; the version number is in the file name, so you can always tell which one you have (it also shows at the bottom of the Activity panel). Older versions are on the [Releases page](https://github.com/Digimo2020/digimo-toolbox/releases).

| System | File | How to start |
|---|---|---|
| Windows 10 / 11 | [`DigimoToolbox-1.1.9.exe`](https://github.com/Digimo2020/digimo-toolbox/releases/download/v1.1.9/DigimoToolbox-1.1.9.exe) | Double-click it. Nothing to install. |
| Mac (Apple Silicon: M1 or newer) | [`DigimoToolbox-Mac-1.1.9.zip`](https://github.com/Digimo2020/digimo-toolbox/releases/download/v1.1.9/DigimoToolbox-Mac-1.1.9.zip) | Unzip, then drag `Digimo Toolbox.app` into Applications. |

The apps are not signed with a paid developer certificate, so the first start shows a warning:

- **Windows:** click **More info**, then **Run anyway**.
- **Mac:** open the app once, close the warning, then go to **System Settings → Privacy & Security** and click **Open Anyway**.

On an Intel Mac, use [Run from source](#run-from-source) instead.

## Shift: copy and move

Drag a file or folder into the window (or pick it), choose where it goes, press Start. While it works you see files travelling from one drive to the other, how much has arrived, how fast it is going and how long is left.

Since version 1.1.5 the window is small and compact, like a utility. The sizing and layout rules are in [docs/UI_RULES.md](docs/UI_RULES.md).

| Choose | Transfer | Finished |
|---|---|---|
| ![Choosing source and destination](docs/setup.png) | ![Transfer in light mode](docs/transfer-light.png) | ![Finished screen](docs/done.png) |

- **Drive to drive view:** file icons fly from the source to the destination, more and faster as the speed rises.
- **Percentage and progress bar** with the amount sent so far.
- **Four numbers:** amount sent, files done, speed, time left.
- **Speed graph** over time, with the peak.
- **Current:** the current file and its own progress bar.
- **Destination drive bar** filling up as data arrives.
- **Queue (version 1.1.1):** while something is copying or moving, press **Add**, pick the next file or folder and press **Queue**. The jobs run one at a time, and each starts by itself when the one before has finished. Waiting jobs can be removed, a stopped or failed job does not stop the rest, and the last screen lists every job. Copy and Move can be mixed.
- **Activity panel:** every file as it arrives, skipped or failed. It is closed at first; open it with the button at the top left, and drag it wider if you need.
- **Light and dark** theme, or follow the system. It also fits a narrow window:

<img src="docs/phone.png" alt="Digimo Toolbox in a narrow window" width="280">

## The other apps

Each tool has its own tab. Since version 1.1.6 they have short names. The **apps button** (nine dots) lists them all, and so does the menu of the Digimo icon.

- **Snap.** **Screen** takes everything, **Area** takes a box you drag. The picture is saved to a folder (default: `Pictures\Digimo Toolbox Captures`) and copied to the clipboard, and the newest pictures show in a gallery next to the controls. On Windows you can also add notes after you select an area: dots, lines, arrows, boxes, circles and text call-outs, in five colors. The **Move** button (first in the toolbar, version 1.1.6) lets you drag a note to another place. The original pixels are never changed.
- **Hue.** Pick any color on screen with a magnifier. Shows HEX, RGB, HSL and more, the closest color name, matching colors, a contrast check, and saved and recent colors.
- **Morph, Picture.** Open, drop or paste a picture, crop it (free or fixed shape), make it smaller by percent or pixels, and save it as PNG, JPG or WebP. Saving always makes a **new** file next to the original (`name-edited.jpg`); the original is never changed.
- **Morph, Folder.** Pick a folder (or drop one), and every picture inside it, including subfolders and mixed types (PNG, JPG, WebP, BMP, GIF, TIFF), is converted to PNG, JPG or WebP. Choose **Original** size, or **Fit**: type a width and a height and each picture is fitted inside that box, always keeping its shape (nothing is stretched, cropped or padded, and small pictures can stay small). The results go into a new folder next to yours, `<name>-converted`; the originals are never changed and nothing is overwritten. A picture that cannot be read is listed and the rest carry on. You can stop at any time.
- **Folio (version 1.1.6, more in 1.1.7 to 1.1.9).** Open or drop a PDF, or click **Sample** for a practice form to try everything on. The tools are beside the page, the pages are on the right, and the zoom bar is below (new layout in 1.1.9).
  - **Move:** drag texts, highlights, drawings and pictures to another place. When the page is zoomed in, drag the page itself.
  - **Zoom:** click the page to zoom in and Shift-click to zoom out, or use the bar below the page. Two fingers on the trackpad, and Ctrl or Cmd with the wheel, +, - or 0, work too. **Fit** shows the whole page again.
  - **Pen:** draw on the page by hand. Choose the color and the thickness. Every line can be moved, resized or removed on its own.
  - **Text:** click on the page and type. Choose a color and size, and drag the text by its handle.
  - **Edit:** click a line of text that is already in the PDF to change or remove it. The old words are really taken out of the file, not covered. The new words use a standard font, so they can look a little different. A scanned page is a picture, so its text cannot be edited, and some PDFs are built in a way that cannot be changed safely: Folio then says so and leaves the text alone.
  - **Mark:** click a line to highlight it, or drag over any part of the page. Yellow, green or pink.
  - **Forms:** if the PDF has boxes to fill in, click them and type. Choose a profile and its details go into the empty boxes with a matching name (English and Portuguese). Choose another profile and those boxes change with it; what you typed yourself stays. **Fill** does it again, for example after you emptied a box. A detail that is too long for its box is cut, and Folio says so. Some official forms, such as the American W-9, give their boxes no readable names: click a box, then a detail. Always check them before you save. Some interactive forms made with Adobe LiveCycle do not show boxes; use **Text** there.
  - **Stash:** choose a profile, then click a saved detail to put it in the box or text you are typing in, or on the page as new text.
  - **Pages:** the bin on a page deletes it. For more than one, tick pages, then **Delete** them or **Extract** them into a new PDF. **Split** saves every page as its own PDF in a new folder. Without a tick, the page you see is used. **Undo** takes back the last thing you added, filled or deleted.
  - **Sign** opens a pad to draw your signature, **Logo** adds a picture. Drag it, or resize it at the corner. **Everywhere** puts it on every page. That works for text and highlights too.
  - **Compress:** Off, Light, Medium or Strong. It makes the pictures inside smaller, so a PDF with only text hardly shrinks.
  - **Save** puts the changes in the original file. **Restore**, next to the message, brings the original back as it was when you opened it, until you open another PDF or close the app. Save refuses when another program changed the file in the meantime, or when the PDF has a certified digital signature.
  - **Export** makes a new PDF. You choose the name and the folder, and the original is not changed.
  - Limits: PDFs with a password or editing protection are refused. The signature is a drawing, not a certified digital signature, and a PDF that already has a certified one loses it in the new copy.

![Folio with a form filled in, a highlight and a text](docs/folio.png)

- **Stash (version 1.1.7, profiles in 1.1.8).** Your details, kept in profiles: one for yourself, one for a company, one for each person you fill in forms for. **Profile** adds one, and the buttons at the top switch between them. Each has rows with a label and its text. The common ones, from name and birthday to tax number and blog, are ready to fill in, and **Add** makes a row for anything else. Changes are saved by themselves. **Undo** brings a deleted row or profile back while its message shows. **Sample** opens the practice form and fills it with the profile you are looking at. The details stay on this computer in a normal, unencrypted file, so do not keep passwords or card numbers there. Details saved with 1.1.7 move into a profile called Main.

![Stash with example details](docs/stash.png)

- **Depot (version 1.1.10).** A library for pictures, videos and sound. Drop files or a whole folder on it, or click **Add**. Depot makes copies in `Pictures\Digimo Toolbox Media`; the originals stay where they are. A file that is already there is not added twice, and two different files with the same name are both kept. Show everything, or only pictures, videos or audio, and click one to open it. Videos, sound and iPhone HEIC pictures show an icon instead of a preview. Depot never deletes anything: click **Folder** and remove files there.

- **Hub (version 1.1.10).** Your links, one click from opening in the browser: Google documents, websites, e-mail addresses. **Add** asks for the link, a name and a folder; type a new folder name to make a folder. The folders are the buttons at the top, and **Search** looks in names, links and folders. A deleted link can be brought back with **Undo** while its message shows. The links stay on this computer. Only web and e-mail links are accepted, so a click can never start a program.
- **Chat (version 1.1.11).** The bar at the bottom switches between **Tools** and **Chat**. Chat is the same team chat as in Digimo Mail. **Sign in with Digimo Mail** opens your browser: sign in there, compare the short code and click **Connect**. The app never sees your password, and it can open the chat only, not your e-mail or files. It keeps its sign-in in the Mac Keychain or the Windows Credential Manager. An administrator first switches on "Digimo Toolbox" for each person. Calls, voice messages and company files stay in Digimo Mail itself. All other tools work without signing in.
- **Two languages (version 1.2.0).** The flags at the bottom right switch between European Portuguese and English at once: the window, the tray or menu bar menu, messages and the screen notes. Nothing that is open is closed. The first time, the app follows the language of the computer. The names of the tools and your own files, links and details are not translated.

**The Digimo icon** sits in the tray on Windows and in the menu bar on a Mac. Its menu has **Full screen**, **Select area**, **Pick color**, **Capture folder**, all the apps, links to the maker's GitHub and LinkedIn (version 1.1.10), **Digimo Toolbox** and **Quit**; on a Mac also **Last picture**. Closing the window hides it and the app keeps running.

- **Windows:** double-click the icon for a full-screen picture. The app can start with Windows.
- **Mac:** **Startup** is a switch in Snap, off by default. Pictures need permission once: **System Settings → Privacy & Security → Screen Recording**.

Notes on a capture work on Windows only. On a Mac, Area and Hue use the system's own tools. The other apps work on both.

## Your files stay safe

- **Checks first.** It counts the files, checks the free space, and refuses to copy a folder into itself.
- **Move on the same drive is instant.** The folder is renamed; no data is copied.
- **One bad file doesn't stop the job.** A file that fails is tried again, and if it still fails Digimo Toolbox skips it, finishes everything else, and lists that file with the reason in plain words (locked, in use, no permission, name too long...).
- **Move to another drive removes an original only after its copy has arrived** and passed the size check. Files that could not be copied stay where they were, untouched.
- **Long Windows paths work** (deep folders past the old 260-character limit).
- **Cancel is clean.** A file being copied is written as `name.bigmove-part` and only gets its real name when complete, so a stopped transfer never leaves a broken file.
- **Same name already there?** Choose **Keep both** (the new one becomes "Photos (2)"), **Replace** or **Skip**.
- **File dates are kept.**

## How it gets its speed

Digimo Toolbox picks the fastest method for the drives involved. These are measurements on one Mac (M-series, internal SSD and a SanDisk USB SSD), not promises for every computer:

| Job | Time |
|---|---|
| Copy a 3 GB file on the same drive (Mac, APFS) | 0.3 s, an instant copy that shares the data until one side changes |
| Move anything on the same drive | instant, a rename |
| Copy a 3 GB file, internal SSD → internal SSD | about 30% faster than a plain copy loop |
| Copy 4,000 small files, internal SSD | about 2.5× faster, four files at a time |
| Copy a 3 GB file, internal SSD → USB SSD | 14 s. The Mac's own `cp` took 16.6 s; the USB drive is the limit |

- **Built-in drives:** the system's own copier (`copyfile` on Mac, `CopyFileEx` on Windows) plus four helper threads for small files.
- **USB and other external drives (faster since version 1.1.3):** files over 8 MB are read ahead while the earlier pieces are being written, so both drives work at the same time. On a Mac these files also skip the memory cache, which made some long copies stall. When macOS reports that both drives are solid state, files up to 8 MB are copied four at a time. Spinning and unknown drives still get one file at a time, because jumping between files slows them down.
- **Windows:** always the system copier, the same one File Explorer uses. Files of 1 GB or more going to a fixed drive skip the system cache, as Microsoft recommends for very large files. This path is tested automatically on Windows for correctness, but its speed has not been measured.
- After copying, everything is flushed to the drive before a move deletes any original.

## How it is tested

Every change is tested automatically on **Windows and Mac** by GitHub ([see the runs](https://github.com/Digimo2020/digimo-toolbox/actions)):

1. 216 tests of all nine tools. The copy and move tests cover identical copies with the system copier and with the plain loop, file dates, keep both / replace / skip, instant same-drive move, move to another drive, originals kept after a failure, clean cancel (also in the middle of a big file), full drive, bad destinations.
2. `Digimo Toolbox.exe` and `Digimo Toolbox.app` are built.
3. Each built app is started with `--selftest`, which makes it copy and move real files and compare them.

What the automatic tests cannot do is click through the window. That is checked in a real window on a Mac; the newest Folio layout has not been looked at on Windows yet.

## Run from source

You need [Python 3.9 or newer](https://www.python.org/downloads/). On Windows tick **Add python.exe to PATH** in the installer.

- **Windows:** double-click `Start Digimo Toolbox (Windows).bat`
- **Mac:** double-click `Start Digimo Toolbox (Mac).command`

The first start installs what is needed into a `.venv` folder next to the app.

Or from a terminal:

```bash
pip install -r requirements.txt
```

```bash
python bigmove.py
```

## Build the apps yourself

- **Windows:** double-click `Build Digimo Toolbox.exe (Windows).bat` → `dist\Digimo Toolbox.exe`
- **Mac:** run `./build-mac-app.sh` → `dist/Digimo Toolbox.app`

The version number lives in one place, `VERSION` in `bigmove.py`, and is shown at the top of the window. Versions start at v1.0.1 and go up by one each release; after 10 the next number rolls over (v1.0.10 → v1.1.0).

An `.exe` can only be built on Windows and an `.app` only on a Mac. GitHub does both for every version tag (`v1.0.1`, …) and attaches them to the release.

## Who makes it

Digimo Toolbox is made by **Kazi Fahim** at Digimo.

- [GitHub](https://github.com/Digimo2020)
- [LinkedIn](https://www.linkedin.com/in/fahimdigital)

## How it is made

| Part | What it does |
|---|---|
| `engine.py` | All copying and moving. Plain Python, no window code. |
| `bigmove.py` | Opens the window ([pywebview](https://pywebview.flowrl.com/)) and connects it to the engine. |
| `pdftool.py` | Folio: draws pages with [pdfium](https://github.com/pypdfium2-team/pypdfium2), writes new files with [pypdf](https://github.com/py-pdf/pypdf). |
| `stash.py` | Stash: the profiles with saved details, in `stash.json` next to the settings. |
| `links.py` | Hub: the saved links, in `links.json` next to the settings. |
| `pulse.py` | Pulse: reads the computer and its drives, tests their speed, finds old temporary files and duplicates, and moves what you choose to the Trash. |
| `account.py` | Signing in with Digimo Mail for the chat: a code, a yes in the browser, and a token that opens the chat only. |
| `media.py` | Depot: the media library, an ordinary folder. |
| `ui/sample-form.pdf` | The practice form. `tests/make_sample_form.py` makes it. |
| `user-docs/GUIDE.md` | The guide for the people who use the app. |
| `tools.py` | The names and icons of the apps, and the maker's links, for the tray and menu bar. |
| `ui/pt.js`, `ui/lang.js`, `lang.py` | The two languages. The app is written in English; `pt.js` is the one list with the Portuguese, `lang.js` shows it in the window and `lang.py` in the menus and notes. A new text needs a line in `pt.js` (a test checks most of them). |
| `ui/index.html`, `ui/style.css`, `ui/app.js` | The window: layout, look and animation. |
| `ui/demo.js` | A fake transfer for previewing the design in a browser (`ui/index.html?demo`). The app never uses it; the screenshots above were taken with it. |
| `tests/` | The tests of all the tools: `python -m unittest discover tests` |
| `.github/workflows/build.yml` | Tests and builds on Windows and Mac. |
