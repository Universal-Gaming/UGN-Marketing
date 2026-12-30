@echo off
setlocal
cd /d "%~dp0"
echo Video setup downloads at least 10 GB of models and dependencies. Allow 30 GB free.
echo Missing full Python and Git can be installed using Windows Package Manager.
choice /C YN /M "Download and install the local video engine and missing prerequisites"
if errorlevel 2 exit /b 0
set "FULLPY="
py -3.12 --version >nul 2>&1
if not errorlevel 1 set "FULLPY=py"
if not defined FULLPY if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "FULLPY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not defined FULLPY (
  where winget >nul 2>&1
  if errorlevel 1 goto manual
  winget install -e --id Python.Python.3.12 --scope user --accept-source-agreements --accept-package-agreements
  if errorlevel 1 goto manual
  if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "FULLPY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
)
if not defined FULLPY goto manual
where git >nul 2>&1
if errorlevel 1 (
  where winget >nul 2>&1
  if errorlevel 1 goto manual
  winget install -e --id Git.Git --scope user --accept-source-agreements --accept-package-agreements
  if errorlevel 1 goto manual
  set "PATH=%LOCALAPPDATA%\Programs\Git\cmd;%ProgramFiles%\Git\cmd;%PATH%"
)
where git >nul 2>&1
if errorlevel 1 goto manual
if "%FULLPY%"=="py" (py -3.12 install.py) else ("%FULLPY%" install.py)
pause
exit /b
:manual
echo Could not automatically locate or install full Python 3.12 and Git. Install manually or reopen this script.
pause
exit /b 1
