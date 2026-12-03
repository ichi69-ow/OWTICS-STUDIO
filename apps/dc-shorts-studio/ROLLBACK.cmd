@echo off
setlocal
cd /d "%~dp0"
set "PYTHONIOENCODING=utf-8"
if not exist ".venv\Scripts\python.exe" (
  echo Run START.cmd once before updating.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" "updater.py" --rollback
set "UPDATE_EXIT=%ERRORLEVEL%"
pause
exit /b %UPDATE_EXIT%
