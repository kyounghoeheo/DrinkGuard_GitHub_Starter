@echo off
setlocal
set PYTHONUTF8=1
cd /d "%~dp0..\.."
uv sync
if errorlevel 1 goto error
uv run -m vision.setup_models
if errorlevel 1 goto error
uv run -m vision.check
if errorlevel 1 goto error
uv run pytest
if errorlevel 1 goto error
echo Ready. Open run.bat for the camera or demo.bat for simulation.
if /I not "%~1"=="--quiet" pause
exit /b 0
:error
echo Setup failed. See the first error above.
if /I not "%~1"=="--quiet" pause
exit /b 1
