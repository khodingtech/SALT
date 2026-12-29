@echo off
setlocal
cd /d "%~dp0"
python -I -B examples\pump\demo.py --open
if errorlevel 1 pause
