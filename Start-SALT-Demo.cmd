@echo off
setlocal
cd /d "%~dp0"
python salt_kit.py demo --open
if errorlevel 1 pause
