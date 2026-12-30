@echo off
cd /d "%~dp0"
if exist "engine\venv\Scripts\python.exe" (
  "engine\venv\Scripts\python.exe" launch.py --ui-only
) else if exist "runtime\python.exe" (
  "runtime\python.exe" launch.py --ui-only
) else (
  py -3.12 --version >nul 2>&1
  if errorlevel 1 (
    echo Python 3.12 x64 is required. Run First Run Setup.cmd first.
    pause
    exit /b 1
  )
  py -3.12 launch.py --ui-only
)
pause
