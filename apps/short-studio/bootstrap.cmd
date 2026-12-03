@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
where py >nul 2>nul && py -3.11 -V >nul 2>nul && goto launcher
if exist "%LocalAppData%\Programs\Python\Python311\python.exe" goto userpy
if exist "%ProgramFiles%\Python311\python.exe" goto syspy
where winget >nul 2>nul || goto missing
winget install --id Python.Python.3.11 -e --source winget --accept-package-agreements --accept-source-agreements
if exist "%LocalAppData%\Programs\Python\Python311\python.exe" goto userpy
if exist "%ProgramFiles%\Python311\python.exe" goto syspy
where py >nul 2>nul && goto launcher
:missing
echo Install Python 3.11 x64 from python.org and reopen START.cmd.
exit /b 1
:launcher
py -3.11 launcher.py %1
exit /b %errorlevel%
:userpy
"%LocalAppData%\Programs\Python\Python311\python.exe" launcher.py %1
exit /b %errorlevel%
:syspy
"%ProgramFiles%\Python311\python.exe" launcher.py %1
exit /b %errorlevel%
