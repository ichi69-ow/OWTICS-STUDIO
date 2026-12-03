@echo off
setlocal
pushd "%~dp0"
call bootstrap.cmd start
if errorlevel 1 pause
popd
