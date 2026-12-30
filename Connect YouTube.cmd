@echo off
cd /d "%~dp0"
if exist "runtime\python.exe" (
  "runtime\python.exe" connect_youtube.py
) else (
  py -3.12 connect_youtube.py
)
pause
