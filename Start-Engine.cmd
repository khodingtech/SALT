@echo off
setlocal
cd /d "%~dp0"
echo Comparing local processing modes. This may take a minute...
python -B salt_engine.py benchmark --open
pause
