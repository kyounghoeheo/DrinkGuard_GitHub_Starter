@echo off
call "%~dp0launch.bat" vision.app --npu --model exaone %*
if errorlevel 1 pause
