@echo off
setlocal
cd /d "%~dp0"
echo Installing ALTESOL Tracker...
where py >nul 2>nul
if errorlevel 1 (
    python -m venv .venv
) else (
    py -3 -m venv .venv
)
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -m unittest discover -s tests -v
if errorlevel 1 goto fail
start "" ".venv\Scripts\pythonw.exe" "%~dp0main.py" --enable-autostart
echo Installed. The widget will open and start with Windows.
exit /b 0
:fail
echo Installation failed. See the messages above.
pause
exit /b 1
