@echo off
cd /d "%~dp0"
py -3.12 install.py --vace
if errorlevel 1 echo Setup failed. See the above error and README.md.
pause
