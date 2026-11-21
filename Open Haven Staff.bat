@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
    echo The project Python environment is missing.
    pause
    exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" "staff_app.py"
