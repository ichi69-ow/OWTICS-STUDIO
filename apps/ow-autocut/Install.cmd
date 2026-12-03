@echo off
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Install.ps1"
if errorlevel 1 (
  echo Installation failed. See install.log.
  pause
  exit /b 1
)
echo Installation complete. Open Start.cmd.
pause
