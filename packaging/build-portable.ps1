$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$src = Join-Path $root 'workspace'
$dist = Join-Path $root 'dist'
$stage = Join-Path $dist 'UGN-Marketing-Preview-25'
if (Test-Path $stage) { Remove-Item $stage -Recurse -Force }
New-Item -ItemType Directory -Path $stage | Out-Null
Copy-Item (Join-Path $src 'launch.py'),(Join-Path $src 'README.md'),(Join-Path $src 'requirements.txt') $stage
Copy-Item (Join-Path $src 'studio'),(Join-Path $src 'migrations') $stage -Recurse
New-Item -ItemType Directory -Path (Join-Path $stage 'web') | Out-Null
Copy-Item (Join-Path $src 'web/dist') (Join-Path $stage 'web') -Recurse
Get-ChildItem $stage -Directory -Recurse -Filter '__pycache__' | Remove-Item -Recurse -Force
$runtime=Join-Path $stage 'runtime'
$zip=Join-Path $dist 'python-embed.zip'
Invoke-WebRequest -UseBasicParsing -Uri 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip' -OutFile $zip
Expand-Archive $zip -DestinationPath $runtime
Add-Content -Path (Join-Path $runtime 'python312._pth') -Value '..','site-packages' -Encoding ascii
& python -m pip install --disable-pip-version-check --only-binary=:all: --target "$runtime\site-packages" -r (Join-Path $src 'requirements.txt')
if ($LASTEXITCODE -ne 0) { throw 'Portable dependency installation failed.' }
Push-Location $stage
try {
  & "$runtime\python.exe" -c "import fastapi, uvicorn, sqlalchemy, alembic, cryptography, segno, imageio_ffmpeg; from PIL import Image,ImageFont; import studio.app; from studio.video import ffmpeg; print(ffmpeg()); print('Portable core imports OK')"
  if ($LASTEXITCODE -ne 0) { throw 'Portable runtime import test failed.' }
} finally { Pop-Location }
# app import creates folders, but fresh package must have no user data.
if (Test-Path (Join-Path $stage 'data')) { Remove-Item (Join-Path $stage 'data') -Recurse -Force }
$artifact=Join-Path $dist 'UGN-Marketing-Preview-25-Windows-x64.zip'
Compress-Archive -Path $stage -DestinationPath $artifact -Force
Get-FileHash $artifact -Algorithm SHA256
