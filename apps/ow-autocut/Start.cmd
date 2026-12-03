@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo Python runtime missing. Run Install.cmd first.
  exit /b 1
)
wscript.exe //nologo "%~dp0Start.vbs"
exit /b 0
