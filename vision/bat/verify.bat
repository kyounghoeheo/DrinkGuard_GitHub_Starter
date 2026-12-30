@echo off
call "%~dp0launch.bat" vision.check
if errorlevel 1 goto done
call "%~dp0launch.bat" unittest discover -s vision/tests -v
:done
pause
