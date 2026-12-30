$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$dist = Join-Path $root 'dist'
$payload = Join-Path $dist 'UGN-Marketing-Preview-23-Windows-x64.zip'
if (!(Test-Path $payload -PathType Leaf)) { throw 'Build the verified portable ZIP first.' }
$hash = (Get-FileHash $payload -Algorithm SHA256).Hash.ToLowerInvariant()
$hashPath = Join-Path $dist 'exe-payload.sha256'
[System.IO.File]::WriteAllText($hashPath, $hash, [System.Text.Encoding]::ASCII)
$compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (!(Test-Path $compiler -PathType Leaf)) { throw 'Windows x64 .NET Framework C# compiler not found.' }
$output = Join-Path $dist 'UGN-Marketing-Preview-23-Windows-x64.exe'
$source = Join-Path $PSScriptRoot 'PortableLauncher.cs'
& $compiler /nologo /target:exe /platform:x64 /optimize+ /debug- /warn:4 /reference:System.IO.Compression.dll /reference:System.IO.Compression.FileSystem.dll "/out:$output" "/resource:$payload,UGN.Payload" "/resource:$hashPath,UGN.Hash" $source
if ($LASTEXITCODE -ne 0 -or !(Test-Path $output -PathType Leaf)) { throw 'Portable EXE compilation failed.' }
Get-FileHash $output -Algorithm SHA256
