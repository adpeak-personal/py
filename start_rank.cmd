@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo Missing rank virtual environment. Run setup_rank.cmd first.
  pause
  exit /b 1
)
if not exist "settings.json" (
  echo Copy settings.sample.json to settings.json and configure login.
  pause
  exit /b 1
)
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0rank_gui.py"
