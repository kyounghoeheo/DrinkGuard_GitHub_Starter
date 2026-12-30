@echo off
setlocal
cd /d "%~dp0..\.."
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -m vision.handoff.mock %*
) else (
  py -3 -m vision.handoff.mock %*
)
if errorlevel 1 pause
