@echo off
powershell.exe -NoProfile -Command "$shortcut=Join-Path ([Environment]::GetFolderPath('Startup')) 'UGN Marketing.lnk'; if(Test-Path -LiteralPath $shortcut){Remove-Item -LiteralPath $shortcut; Write-Host 'Startup shortcut removed.'}else{Write-Host 'No shortcut installed.'}"
pause
