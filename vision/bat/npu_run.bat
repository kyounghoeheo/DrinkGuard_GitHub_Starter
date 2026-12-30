@echo off
call "%~dp0launch.bat" vision.app --npu %*
if errorlevel 1 pause
