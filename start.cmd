@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -X utf8 launch.py --open --seed
) else (
  python -X utf8 launch.py --open --seed
)
if errorlevel 1 pause
