@echo off
cd /d "%~dp0"
if not exist "engine\venv\Scripts\python.exe" (
  echo Run Install Video Engine.cmd first. Base marketing works without it.
  pause
  exit /b 1
)
"engine\venv\Scripts\python.exe" launch.py
pause
