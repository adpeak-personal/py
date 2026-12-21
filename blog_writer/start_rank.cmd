@echo off
if not exist "%~dp0.venv\Scripts\pythonw.exe" (
    echo Python virtual environment is missing. See blog_writer\README.md.
    pause
    exit /b 1
)
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0..\rank_gui.py"
