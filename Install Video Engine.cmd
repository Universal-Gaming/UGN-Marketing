@echo off
cd /d "%~dp0"
py -3.12 --version >nul 2>&1
if errorlevel 1 (echo Run First Run Setup.cmd and reopen this window first. & pause & exit /b 1)
where git >nul 2>&1
if errorlevel 1 (
  echo Git for Windows is required. Install it from git-scm.com then reopen this script.
  pause
  exit /b 1
)
echo Video setup downloads at least 10 GB of models plus dependencies. Allow 30 GB free.
choice /C YN /M "Download and install the local video engine"
if errorlevel 2 exit /b 0
py -3.12 install.py
pause
