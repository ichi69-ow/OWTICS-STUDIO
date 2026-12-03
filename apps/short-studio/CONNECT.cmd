@echo off
setlocal
pushd "%~dp0"
call bootstrap.cmd connect
pause
popd
