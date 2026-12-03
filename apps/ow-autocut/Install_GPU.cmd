@echo off
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Install.ps1" -GpuForce
if errorlevel 1 (
  echo GPU setup failed. See install.log.
  pause
  exit /b 1
)
echo GPU setup complete. Open Start.cmd.
pause
