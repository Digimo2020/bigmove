#!/bin/bash
# Makes Digimo Toolbox.app (in dist/) that you can drag into Applications.
set -e
cd "$(dirname "$0")"
[ -x .venv/bin/python ] || python3 -m venv .venv
.venv/bin/python -m pip --version >/dev/null 2>&1 || .venv/bin/python -m ensurepip --upgrade >/dev/null
.venv/bin/python -m pip install --quiet -r requirements.txt pyinstaller
.venv/bin/pyinstaller --noconfirm --clean --windowed --name "Digimo Toolbox" --icon brand/app-icon.icns --add-data "ui:ui" --add-data "brand/app-icon.ico:brand" --add-data "brand/tray-icon.ico:brand" bigmove.py
echo "Done: dist/Digimo Toolbox.app"
