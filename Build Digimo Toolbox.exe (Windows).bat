@echo off
rem Makes one Digimo Toolbox.exe you can copy to any Windows 10/11 PC (no Python needed there).
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" ( py -3 -m venv .venv || python -m venv .venv )
".venv\Scripts\python.exe" -m pip install --quiet -r requirements.txt pyinstaller
".venv\Scripts\pyinstaller.exe" --noconfirm --clean --windowed --onefile --name "Digimo Toolbox" --icon brand\app-icon.ico --add-data "ui;ui" --add-data "brand\app-icon.ico;brand" --add-data "brand\tray-icon.ico;brand" bigmove.py
echo.
echo Done: dist\Digimo Toolbox.exe
pause
