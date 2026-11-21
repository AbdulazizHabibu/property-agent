@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
    echo Project environment missing.
    pause
    exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" "role_app.py"
