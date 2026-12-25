@echo off
setlocal
cd /d "%~dp0"
if not exist "studio-workflows" mkdir "studio-workflows"
python -B salt_studio.py --folder studio-workflows --db studio-workflows/studio.db --builder --open
if errorlevel 1 pause
