@echo off
cd /d "%~dp0"
if exist "runtime\python.exe" goto ready
py -3.12 --version >nul 2>&1
if not errorlevel 1 goto ready
where winget >nul 2>&1
if errorlevel 1 (
  echo Install Python 3.12 x64 from python.org and enable the Python launcher.
  pause
  exit /b 1
)
echo Setup can install Python 3.12 using the Windows Package Manager.
choice /C YN /M "Install Python 3.12 now"
if errorlevel 2 exit /b 0
winget install -e --id Python.Python.3.12 --scope user
if errorlevel 1 (echo Setup failed. Install Python 3.12 x64 manually. & pause & exit /b 1)
echo Python setup finished. Reopen this folder and run Start UGN Marketing.cmd.
pause
exit /b 0
:ready
echo Python is available. Starting UGN Marketing.
call "Start UGN Marketing.cmd"
