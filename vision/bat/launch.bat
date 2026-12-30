@echo off
setlocal
set PYTHONUTF8=1
cd /d "%~dp0..\.."
uv run -m %*
exit /b %errorlevel%
