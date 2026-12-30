$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$source = Join-Path $root 'dist\UGN-Marketing-Preview-24-Windows-x64.exe'
$test = Join-Path ([System.IO.Path]::GetTempPath()) ('UGN EXE smoke ' + [guid]::NewGuid().ToString('N'))
$procs = @()
function Wait-LocalApp($exe, $dir) {
    $out = Join-Path $dir 'stdout.txt'
    $err = Join-Path $dir 'stderr.txt'
    $process = Start-Process -FilePath $exe -ArgumentList '--no-browser' -PassThru -RedirectStandardOutput $out -RedirectStandardError $err
    $script:procs += $process
    $url = $null
    for ($i=0; $i -lt 150; $i++) {
        if ($process.HasExited) { throw "EXE exited: $(Get-Content $err -Raw)" }
        if (Test-Path $out) {
            $content=Get-Content $out -Raw
            if (![string]::IsNullOrEmpty($content)) {
                $m=[regex]::Match($content, 'http://127\.0\.0\.1:\d+')
                if ($m.Success) { $url=$m.Value; break }
            }
        }
        Start-Sleep -Milliseconds 200
    }
    if (!$url) { throw "Local workstation startup timed out. $(Get-Content $out -Raw) $(Get-Content $err -Raw)" }
    $status = Invoke-RestMethod "$url/api/status" -TimeoutSec 10
    if (!$status.preview -or !$status.token) { throw 'Portable app did not start in local UI mode.' }
    $app = Invoke-WebRequest "$url/" -TimeoutSec 10
    if ($app.Content -notmatch 'PREVIEW 24') { throw 'Unexpected UI version.' }
    $script = Invoke-WebRequest "$url/preview23.js" -TimeoutSec 10
    if ($script.StatusCode -ne 200) { throw 'Missing bundled Preview 24 assets.' }
    return @{ url=$url; token=$status.token }
}
try {
    New-Item -ItemType Directory -Path $test | Out-Null
    $one=Join-Path $test 'First installation'; $two=Join-Path $test 'Second installation'
    New-Item -ItemType Directory -Path $one,$two | Out-Null
    $name=Split-Path -Leaf $source
    $exe1=Join-Path $one $name; $exe2=Join-Path $two $name
    Copy-Item $source $exe1; Copy-Item $source $exe2
    & $exe1 --extract-only
    if ($LASTEXITCODE -ne 0) { throw 'First-run extraction failed.' }
    $files1=Join-Path $one (([System.IO.Path]::GetFileNameWithoutExtension($name))+'-files')
    if (Test-Path (Join-Path $files1 'data')) { throw 'Fresh EXE contains data before launch.' }
    $app1=Wait-LocalApp $exe1 $one
    $fresh=Invoke-RestMethod "$($app1.url)/api/social/state" -TimeoutSec 10
    if (($fresh.brands | ConvertTo-Json -Compress) -ne '{}' -or @($fresh.posts).Count -ne 0) { throw 'First installation is not fresh.' }
    $profile=@{name='UGN EXE Test';starter='Original local test community';site='https://example.com/';community='';tags='';prompt='Original test visual'} | ConvertTo-Json
    $created=Invoke-RestMethod "$($app1.url)/api/social/profile" -Method POST -ContentType 'application/json' -Headers @{'X-UGN-Token'=$app1.token} -Body $profile -TimeoutSec 10
    if (!$created.brand) { throw 'Profile creation failed.' }
    $saved=Get-Content (Join-Path $files1 'data\profiles.json') -Raw | ConvertFrom-Json
    if ($saved.PSObject.Properties.Name -notcontains $created.brand) { throw 'Local profile was not persisted.' }
    $app2=Wait-LocalApp $exe2 $two
    $fresh2=Invoke-RestMethod "$($app2.url)/api/social/state" -TimeoutSec 10
    if (($fresh2.brands | ConvertTo-Json -Compress) -ne '{}' -or @($fresh2.posts).Count -ne 0) { throw 'Second EXE installation shares user data.' }
    if ($app1.url -eq $app2.url) { throw 'The two portable installations unexpectedly share a server.' }
    Write-Host 'Windows EXE smoke passed: compiled single-file extraction, bundled runtime, Preview 24 UI, local profile persistence, independent fresh installations.'
} finally {
    foreach ($p in $procs) { if (!$p.HasExited) { & taskkill.exe /PID $p.Id /T /F 2>$null | Out-Null } }
    Start-Sleep -Milliseconds 700
    if (Test-Path $test) { Remove-Item $test -Recurse -Force -ErrorAction SilentlyContinue }
}
