@echo off
setlocal
title AgentEval - Qwen Plus - 20 samples
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -X utf8 -m scripts.run_hard_judge qwen
) else (
  python -X utf8 -m scripts.run_hard_judge qwen
)
if errorlevel 1 pause
endlocal
