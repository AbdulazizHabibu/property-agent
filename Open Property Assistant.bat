@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
    echo The project Python environment is missing. Please ask for setup help.
    pause
    exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" "desktop_app.py"
