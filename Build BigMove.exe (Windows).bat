@echo off
rem Makes one BigMove.exe you can copy to any Windows 10/11 PC (no Python needed there).
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" ( py -3 -m venv .venv || python -m venv .venv )
".venv\Scripts\python.exe" -m pip install --quiet -r requirements.txt pyinstaller
".venv\Scripts\pyinstaller.exe" --noconfirm --clean --windowed --onefile --name BigMove --add-data "ui;ui" --hidden-import pystray._win32 bigmove.py
echo.
echo Done: dist\BigMove.exe
pause
