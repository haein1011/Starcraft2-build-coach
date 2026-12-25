@echo off
cd /d "%~dp0"
where pyw >nul 2>nul
if %errorlevel%==0 (
  start "" pyw -3 sc2_coach.pyw
  exit /b
)
python -c "import tkinter" >nul 2>nul
if %errorlevel%==0 (
  start "" pythonw sc2_coach.pyw
  exit /b
)
echo Python is not installed. Install it from https://www.python.org/downloads/
echo and check "Add Python to PATH", then run this file again.
pause
