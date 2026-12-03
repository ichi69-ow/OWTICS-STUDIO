@echo off
for %%F in ("%~dp0*.exe") do (
  if exist "%%~fF" (
    start "" "%%~fF"
    exit /b 0
  )
)
echo Studio launcher not found. Please keep the program folder together.
pause
