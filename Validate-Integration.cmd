@echo off
setlocal
cd /d "%~dp0"
echo Running the shop and accounts check with fictional orders...
python -B examples\handoff\validate.py --open
if errorlevel 1 pause
