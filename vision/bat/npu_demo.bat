@echo off
call "%~dp0launch.bat" vision.app --npu --demo
if errorlevel 1 pause
