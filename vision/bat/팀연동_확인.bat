@echo off
call "%~dp0launch.bat" vision.handoff.check
if errorlevel 1 echo Check failed. See the first error above.
pause
