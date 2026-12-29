@echo off
setlocal
cd /d "%~dp0"
python -I -B examples\app\check.py
if errorlevel 1 (
  echo Check that Python 3.10 or later is on PATH and the whole ZIP was extracted.
  pause
  exit /b 1
)
pause
