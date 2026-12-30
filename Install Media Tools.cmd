@echo off
cd /d "%~dp0"
echo Download and verify FFmpeg locally (about 31 MB). No administrator needed.
choice /C YN /M "Install media tools"
if errorlevel 2 exit /b 0
if exist "runtime\python.exe" (
  "runtime\python.exe" dependencies.py
) else (
  py -3.12 dependencies.py
)
pause
