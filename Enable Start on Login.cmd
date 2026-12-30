@echo off
cd /d "%~dp0"
powershell.exe -NoProfile -Command "$choice=Read-Host 'Start full manager and GPU engine on sign-in? [y/N]'; $script=if($choice -eq 'y'){'Start UGN Marketing with Video.cmd'}else{'Start UGN Marketing.cmd'}; $shell=New-Object -ComObject WScript.Shell; $folder=[Environment]::GetFolderPath('Startup'); $shortcut=$shell.CreateShortcut((Join-Path $folder 'UGN Marketing.lnk')); $shortcut.TargetPath=(Join-Path (Get-Location) $script); $shortcut.WorkingDirectory=(Get-Location).Path; $shortcut.WindowStyle=7; $shortcut.Save(); Write-Host 'Startup shortcut installed for your Windows user.'"
pause
