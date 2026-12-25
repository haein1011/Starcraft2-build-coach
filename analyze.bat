@echo off
cd /d "%~dp0"
set PY=python
where py >nul 2>nul
if %errorlevel%==0 set PY=py -3
%PY% -c "import sc2reader" >nul 2>nul
if errorlevel 1 (
  echo Installing sc2reader, only needed once...
  %PY% -m pip install --user sc2reader
)
%PY% replay_report.py
if errorlevel 1 pause
