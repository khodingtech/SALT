@echo off
setlocal
cd /d "%~dp0"
python salt_studio.py --folder examples --db studio.db --open
if errorlevel 1 pause
