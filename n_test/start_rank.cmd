@echo off
setlocal
cd /d "%~dp0"
set "PYTHONW=%~dp0.venv\Scripts\pythonw.exe"
if not exist "%PYTHONW%" set "PYTHONW=%~dp0..\n_rank\.venv\Scripts\pythonw.exe"
if not exist "%PYTHONW%" (
  echo Missing Playwright virtual environment. Run setup_rank.cmd first.
  pause
  exit /b 1
)
start "" "%PYTHONW%" "%~dp0rank_gui.py"
