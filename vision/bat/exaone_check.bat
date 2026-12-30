@echo off
call "%~dp0launch.bat" ai.probe --model exaone
if errorlevel 1 goto done
call "%~dp0launch.bat" ai.check --model exaone
:done
pause
