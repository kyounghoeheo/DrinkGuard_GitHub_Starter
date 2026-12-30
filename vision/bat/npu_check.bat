@echo off
call "%~dp0launch.bat" ai.probe
if errorlevel 1 goto done
call "%~dp0launch.bat" ai.check
:done
pause
