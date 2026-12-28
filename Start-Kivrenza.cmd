@echo off
setlocal
pushd "%~dp0"
python -B -m kivrenza_play
if errorlevel 1 pause
popd
