@echo off
setlocal
cd /d "%~dp0"
set "PYTHON=%~dp0.venv\Scripts\python.exe"
if not exist "%PYTHON%" (
  echo Missing virtual environment. Run setup_rank.cmd first.
  exit /b 1
)
"%PYTHON%" -m pip install "pyinstaller>=6.12,<7"
if errorlevel 1 exit /b 1
"%PYTHON%" -m PyInstaller --noconfirm --windowed --onefile --noupx --name NRank --collect-data playwright --specpath ".build" --workpath ".build" --distpath "dist" "rank_gui.py"
if errorlevel 1 exit /b 1
copy /y "settings.sample.json" "dist\settings.sample.json" >nul
if errorlevel 1 exit /b 1
copy /y "README-rank.md" "dist\README-rank.md" >nul
if errorlevel 1 exit /b 1
echo Built: %~dp0dist\NRank.exe
