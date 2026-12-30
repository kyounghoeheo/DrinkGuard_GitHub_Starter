@echo off
call "%~dp0launch.bat" vision.app --npu --demo --model exaone
if errorlevel 1 pause
