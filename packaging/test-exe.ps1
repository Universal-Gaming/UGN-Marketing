$ErrorActionPreference='Stop'
$root=Split-Path -Parent $PSScriptRoot
$source=Join-Path $root 'dist\UGN-Marketing-Preview-26-Windows-x64.exe'
$test=Join-Path ([System.IO.Path]::GetTempPath()) ('UGN26 smoke '+[guid]::NewGuid().ToString('N'))
$procs=@()
function Start-App($dir) {
  New-Item -ItemType Directory -Path $dir | Out-Null
  $exe=Join-Path $dir (Split-Path -Leaf $source)
  Copy-Item $source $exe
  $out=Join-Path $dir 'out.txt';$err=Join-Path $dir 'err.txt'
  $p=Start-Process -FilePath $exe -ArgumentList '--no-browser' -PassThru -RedirectStandardOutput $out -RedirectStandardError $err
  $script:procs += $p
  $url=$null
  for($i=0;$i -lt 300;$i++){
    if($p.HasExited){throw "EXE exited: $(Get-Content $err -Raw)"}
    if(Test-Path $out){$outputText=Get-Content $out -Raw;if(![string]::IsNullOrEmpty($outputText)){$m=[regex]::Match($outputText,'http://127\.0\.0\.1:\d+');if($m.Success){$url=$m.Value;break}}}
    Start-Sleep -Milliseconds 250
  }
  if(!$url){throw 'EXE did not print startup URL'}
  $ready=$false
  for($i=0;$i -lt 100;$i++){try{$h=Invoke-RestMethod "$url/api/health" -TimeoutSec 2;if($h.ok){$ready=$true;break}}catch{};Start-Sleep -Milliseconds 200}
  if(!$ready){throw "App health failed: $(Get-Content $err -Raw)"}
  if(!(Invoke-RestMethod "$url/api/state").setup){throw 'Installation was not fresh'}
  $files=Join-Path $dir (([IO.Path]::GetFileNameWithoutExtension($source))+'-files')
  $code=Get-Content (Join-Path $files 'data\setup-code.txt') -Raw
  return @{url=$url;files=$files;code=$code.Trim()}
}
try {
  New-Item -ItemType Directory -Path $test | Out-Null
  $one=Start-App (Join-Path $test 'One')
  if((Invoke-WebRequest "$($one.url)/").Content -notmatch 'UGN Marketing'){throw 'Unexpected UI'}
  $body=@{name='Windows tester';workspace_name='EXE test';username='test-user';password='password test 123';code=$one.code}|ConvertTo-Json
  $r=Invoke-RestMethod "$($one.url)/api/setup" -Method POST -ContentType 'application/json' -Body $body -SessionVariable session
  if(!$r.ok){throw 'Account setup failed'}
  $me=Invoke-RestMethod "$($one.url)/api/me" -WebSession $session
  if($me.workspaces[0].name -ne 'EXE test'){throw 'Workspace was not persisted'}
  $two=Start-App (Join-Path $test 'Two')
  if($two.url -eq $one.url){throw 'Portable installs share a port'}
  if(!(Invoke-RestMethod "$($two.url)/api/state").setup){throw 'Second copy shares data'}
  Write-Host 'Windows EXE smoke passed: fresh extraction, bundled dependencies, fresh local workspace and separate installs.'
} finally {
  foreach($p in $procs){if(!$p.HasExited){& taskkill.exe /PID $p.Id /T /F 2>$null|Out-Null}}
  Start-Sleep -Milliseconds 700
  if(Test-Path $test){Remove-Item $test -Recurse -Force -ErrorAction SilentlyContinue}
}
