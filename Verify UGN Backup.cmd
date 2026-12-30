@echo off
cd /d "%~dp0"
if exist "runtime\python.exe" (
  "runtime\python.exe" backup21.py verify
) else (
  py -3.12 backup21.py verify
)
pause
