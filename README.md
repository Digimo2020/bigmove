# BigMove

[![Test and build](https://github.com/Digimo2020/bigmove/actions/workflows/build.yml/badge.svg)](https://github.com/Digimo2020/bigmove/actions/workflows/build.yml)

**Copy or move big files and folders on Windows and Mac, and watch it happen.**

### ⬇ [Download for Windows (BigMove-1.0.3.exe)](https://github.com/Digimo2020/bigmove/releases/download/v1.0.3/BigMove-1.0.3.exe) &nbsp;·&nbsp; ⬇ [Download for Mac (BigMove-Mac-1.0.3.zip)](https://github.com/Digimo2020/bigmove/releases/download/v1.0.3/BigMove-Mac-1.0.3.zip)

Drag a file or folder into the window (or pick it), choose where it goes, press Start. While it works you see files travelling from one drive to the other, each finished file landing and filling up the destination, how fast it is going and how long is left.

![BigMove copying a folder to another drive](docs/transfer-dark.png)

## Download

These links give the newest version; the version number is in the file name, so you can always tell which one you have (it also shows at the top of the app window). Older versions are on the [Releases page](https://github.com/Digimo2020/bigmove/releases).

| System | File | How to start |
|---|---|---|
| Windows 10 / 11 | [`BigMove-1.0.3.exe`](https://github.com/Digimo2020/bigmove/releases/download/v1.0.3/BigMove-1.0.3.exe) | Double-click it. Nothing to install. |
| Mac (Apple Silicon: M1 or newer) | [`BigMove-Mac-1.0.3.zip`](https://github.com/Digimo2020/bigmove/releases/download/v1.0.3/BigMove-Mac-1.0.3.zip) | Unzip, then drag `BigMove.app` into Applications. |

The apps are not signed with a paid developer certificate, so the first start shows a warning:

- **Windows:** click **More info**, then **Run anyway**.
- **Mac:** open the app once, close the warning, then go to **System Settings → Privacy & Security** and click **Open Anyway**.

On an Intel Mac, use [Run from source](#run-from-source) instead.

## What you see

| Choose | Copying | Finished |
|---|---|---|
| ![Choosing source and destination](docs/setup.png) | ![Copying, in light mode](docs/transfer-light.png) | ![Finished screen](docs/done.png) |

- **Short setup screen.** Pick a source and a destination, choose Copy or Move, press Start. While it counts the files you see a live count, a sweeping line and how fast it is counting, and you can already press **Start copying now**.
- **A big drive-to-drive drawing**, in the style of [Hairline](https://github.com/lucasmarkes/hairline): files ride a belt from the source drive into the destination at the real speed, three lanes in turbo. The drawing leans a little towards your pointer. Files waiting for your answer are set down beside the source.
- **The percentage on the right** of the drawing, in a ring, with the amount sent so far.
- **A landing strip underneath.** The destination is drawn as a grid of cells that fill as data arrives. Every file that really finishes drops into the cell being filled. Point at a cell to see which slice of the transfer it stands for and whether it has arrived.
- **Four numbers:** amount sent, files done, speed, time left.
- **Time left is always shown:** a number as soon as any data has moved (from the last 10 seconds, or the average if things pause), plus the clock time it should finish.
- **Speed graph** over time, with the peak, and **Now sending**: the current file and its own progress bar.
- **Tray icon (Windows):** shows progress; point at it for the percent and time left. Close the window during a transfer, or press **Hide to tray**, and the transfer keeps going there. It pops up a note when a file needs you or the transfer ends.
- **Activity panel:** every file as it arrives, skipped or failed. You can close it or drag it wider.
- **Auto, Light or Dark.** Three buttons at the top right. **Auto** follows your computer's light or dark setting. Dark is used the first time, and also when the computer gives no answer. Your choice is remembered.
- **About card** (the **i** button): what BigMove does, who made it, and links to the maker's LinkedIn and this page.
- It also fits a narrow window:

<img src="docs/phone.png" alt="BigMove in a narrow window, dark" width="280">

| Dark | About |
|---|---|
| ![Copying, in dark mode](docs/transfer-dark.png) | <img src="docs/about.png" alt="The About card" width="320"> |

## Your files stay safe

- **Starts at once, and counts only once.** BigMove starts counting as soon as you pick the folders (several folders at the same time, fewer on a spinning disk or USB drive). Press Start whenever you like: the copy follows the same count, sending what was found so far straight away, and nothing is counted twice. The totals and time left say "at least" until counting is done. Free space is still checked: against the full count when it is ready, or file by file while counting, and it stops cleanly (keeping what arrived) if the drive would fill. It also refuses to copy a folder into itself.
- **Checks the destination drive really works.** Before copying, BigMove saves a small test file and forces it onto the disk. A drive that has dropped off the computer can still show in Explorer while Windows quietly loses what is written to it; BigMove refuses such a drive. If it stops working during a transfer, everything pauses behind one question (**Try again** or **Stop**) instead of failing file by file, and a move never removes an original unless its copy is on a drive that still works.
- **Move on the same drive is instant.** The folder is renamed; no data is copied.
- **One bad file doesn't stop the job, and you decide what happens to it.** A file that fails is tried again. If it still fails, BigMove puts it on hold and asks you, in plain words, why (in use by another program, no permission, name too long...). Press **Try again** (for example after closing that program) or **Skip**. All the other files keep copying while you decide. The same goes for an original that can't be removed after a move.
- **Move to another drive removes an original only after its copy has arrived** and passed the size check. Files that could not be copied stay where they were, untouched.
- **Long Windows paths work** (deep folders past the old 260-character limit).
- **Cancel is clean.** A file being copied is written as `name.bigmove-part` and only gets its real name when complete, so a stopped transfer never leaves a broken file.
- **Same name already there?** Choose **Keep both** (the new one becomes "Photos (2)"), **Replace** or **Skip**.
- **File dates are kept.**

## How it gets its speed

BigMove picks the fastest method for the drives involved. These are measurements on one Mac (M-series, internal SSD and a SanDisk USB SSD), not promises for every computer:

| Job | Time |
|---|---|
| Copy a 3 GB file on the same drive (Mac, APFS) | 0.3 s, an instant copy that shares the data until one side changes |
| Move anything on the same drive | instant, a rename |
| Copy a 3 GB file, internal SSD → internal SSD | about 30% faster than a plain copy loop |
| Copy 4,000 small files, internal SSD | about 2.5× faster, four files at a time |
| Copy a 3 GB file, internal SSD → USB SSD | 14 s. The Mac's own `cp` took 16.6 s; the USB drive is the limit |

- **Built-in drives:** the system's own copier (`copyfile` on Mac, `CopyFileEx` on Windows) plus four helper threads for small files (**turbo**) when both drives are SSDs. Measured on an NVMe SSD with 3,000 small files and one 400 MB file: one at a time 3.97 s, four at a time 1.67 s, eight at a time 1.76 s, so four it is.
- **Spinning hard drives** (including USB ones) get one file at a time: several at once makes the head jump between files. BigMove asks Windows whether a drive has a seek penalty; if the drive does not answer within 3 seconds, it falls back to four.
- **USB and other external drives:** one file at a time with a plain 8 MB loop. In the measurements the system copier and helper threads were *slower* there.
- **Windows:** always the system copier, the same one File Explorer uses. Files of 1 GB or more going to a fixed drive skip the system cache, as Microsoft recommends for very large files. This path is tested automatically on Windows for correctness, but its speed has not been measured.
- After copying, everything is flushed to the drive before a move deletes any original.

## How it is tested

Every change is tested automatically on **Windows and Mac** by GitHub ([see the runs](https://github.com/Digimo2020/bigmove/actions)):

1. 54 tests of the copy and move engine: identical copies with the system copier and with the plain loop, file dates, keep both / replace / skip, instant same-drive move, move to another drive, originals kept after a failure, clean cancel (also in the middle of a big file), full drive, bad destinations, a dead drive, and counting (the parallel count matches a plain walk, folders come before their files, and a copy follows a count without counting again).
2. `BigMove.exe` and `BigMove.app` are built.
3. Each built app is started with `--selftest`, which makes it copy and move real files and compare them.

What the automatic tests cannot do is click through the window. That was checked by hand, on a Mac and on Windows.

## Run from source

You need [Python 3.9 or newer](https://www.python.org/downloads/). On Windows tick **Add python.exe to PATH** in the installer.

- **Windows:** double-click `Start BigMove (Windows).bat`
- **Mac:** double-click `Start BigMove (Mac).command`

The first start installs what is needed into a `.venv` folder next to the app.

Or from a terminal:

```bash
pip install -r requirements.txt
```

```bash
python bigmove.py
```

## Build the apps yourself

- **Windows:** double-click `Build BigMove.exe (Windows).bat` → `dist\BigMove.exe`
- **Mac:** run `./build-mac-app.sh` → `dist/BigMove.app`

The version number lives in one place, `VERSION` in `bigmove.py`, and is shown at the top of the window. Versions start at v1.0.1 and go up by one each release; after 10 the next number rolls over (v1.0.10 → v1.1.0).

An `.exe` can only be built on Windows and an `.app` only on a Mac. GitHub does both for every version tag (`v1.0.1`, …) and attaches them to the release.

## How it is made

| Part | What it does |
|---|---|
| `engine.py` | All copying and moving. Plain Python, no window code. |
| `bigmove.py` | Opens the window ([pywebview](https://pywebview.flowrl.com/)) and connects it to the engine. |
| `ui/index.html`, `ui/style.css`, `ui/app.js` | The window: layout, look and logic. |
| `ui/flowfig.js` | The drive-to-drive drawing (Hairline style). |
| `ui/landing.js` | The landing strip: the destination as cells that fill as files arrive. |
| `ui/demo.js` | A fake transfer for previewing the design in a browser (`ui/index.html?demo`). The app never uses it; the screenshots above were taken with it. |
| `tests/` | The engine tests: `python -m unittest discover tests` |
| `.github/workflows/build.yml` | Tests and builds on Windows and Mac. |

## About

BigMove copies and moves big files and folders, starts at once, shows the time left, and asks you about any file that gets stuck while the others keep going.

Made by **Fahim**: [LinkedIn](https://www.linkedin.com/in/fahimdigital/) · [GitHub](https://github.com/Digimo2020/bigmove). Built with help from Claude.

The drive drawing follows the look of [Hairline](https://github.com/lucasmarkes/hairline) by lucasmarkes (MIT licence). It is drawn from scratch in this project; no Hairline code is included.

BigMove is free and open source under the [MIT licence](LICENSE).
