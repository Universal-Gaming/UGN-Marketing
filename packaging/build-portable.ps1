$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$dist = Join-Path $root 'dist'
$stage = Join-Path $dist 'UGN-Marketing-Preview-23'
if (Test-Path $stage) { Remove-Item $stage -Recurse -Force }
New-Item -ItemType Directory -Path $stage | Out-Null
Get-ChildItem $root -File | Where-Object { $_.Extension -in '.py','.cmd','.md' } | Copy-Item -Destination $stage
Copy-Item (Join-Path $root 'web') $stage -Recurse
$runtime = Join-Path $stage 'runtime'
$zip = Join-Path $dist 'python-embed.zip'
Invoke-WebRequest -UseBasicParsing -Uri 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip' -OutFile $zip
Expand-Archive $zip -DestinationPath $runtime
$pth = Join-Path $runtime 'python312._pth'
Add-Content -Path $pth -Value '..' -Encoding ascii
# Bundle the same Pillow build exercised by CI, including its wheel license metadata.
$pillowVersion = & python -c "import PIL; print(PIL.__version__)"
if ($LASTEXITCODE -ne 0) { throw 'Pillow version detection failed' }
& python -m pip install --disable-pip-version-check --only-binary=:all: --no-deps --target "$runtime\site-packages" "pillow==$pillowVersion"
if ($LASTEXITCODE -ne 0) { throw 'Portable Pillow installation failed' }
Add-Content -Path $pth -Value 'site-packages' -Encoding ascii
# Verify the portable Python can import all core modules without a system Python.
Push-Location $stage
try {
  & "$runtime\python.exe" -c "import ssl, launch, studio, social, writing, marketing, images, credentials, campaigns, storyboards, captions, narration, videoedit, dependencies, meta_publish, templates, tiktok_upload, branding, effects, extra_publish, growth, growth_lab, bulk_creative, production, timeline, promo_auto, model_setup, speech_to_text, creative16, clip_intelligence, video17, campaign17, command18, automation19, control20, strategy21, backup21, growth22, model_manager22, intelligence23; from PIL import Image, ImageFont; Image.new('RGB',(32,32)); ImageFont.load_default(size=16); print('Portable core imports OK')"
  if ($LASTEXITCODE -ne 0) { throw 'Portable runtime import test failed' }
} finally { Pop-Location }
$artifact = Join-Path $dist 'UGN-Marketing-Preview-23-Windows-x64.zip'
Compress-Archive -Path $stage -DestinationPath $artifact -Force
Get-FileHash $artifact -Algorithm SHA256
