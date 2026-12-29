@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -X utf8 -m scripts.start_qwen
) else (
  python -X utf8 -m scripts.start_qwen
)
if errorlevel 1 pause
endlocal
