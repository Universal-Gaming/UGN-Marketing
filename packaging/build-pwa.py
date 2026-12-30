"""Produce the Pages PWA from the same local-only mobile planner used in native builds."""
from pathlib import Path
from hashlib import sha256
import shutil, sys
from PIL import Image, ImageOps

root=Path(__file__).resolve().parents[1]
target=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else root/'dist'/'pages'
if target.exists():
    raise SystemExit('Output directory must not already exist')
shutil.copytree(root/'docs', target)
app=target/'app'
shutil.copytree(root/'mobile'/'web',app)
for p in (root/'mobile'/'pwa').iterdir():
    if p.is_file(): shutil.copy2(p,app/p.name)

# Derivative app icons use the existing official UGN artwork, not external assets.
logo=Image.open(app/'ugn-studios.jpeg').convert('RGB')
for n,name in ((192,'icon-192.png'),(512,'icon-512.png'),(180,'apple-touch-icon.png')):
    ImageOps.fit(logo,(n,n),method=Image.Resampling.LANCZOS).save(app/name,optimize=True)
mask=Image.new('RGB',(512,512),'#090e1e')
mark=ImageOps.contain(logo,(288,288),method=Image.Resampling.LANCZOS)
mask.paste(mark,((512-mark.width)//2,(512-mark.height)//2))
mask.save(app/'icon-maskable-512.png',optimize=True)
p=app/'index.html';s=p.read_text(encoding='utf-8')
s=s.replace('<title>UGN Marketing Mobile</title>','<title>UGN Marketing — Installable Mobile Workspace</title><meta name="apple-mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-status-bar-style" content="default"><meta name="apple-mobile-web-app-title" content="UGN Marketing"><link rel="manifest" href="manifest.webmanifest"><link rel="apple-touch-icon" href="apple-touch-icon.png"><link rel="icon" href="icon-192.png"><link rel="stylesheet" href="pwa.css">')
s=s.replace('UGN STUDIOS · Mobile Preview 1','UGN STUDIOS · Web Preview 1')
s=s.replace('<section id="home" class="page">','''<section id="home" class="page"><p id="offlineStatus" class="offline-status" role="status">Preparing offline access…</p><section id="installPanel" class="install-panel"><h2>Install UGN Marketing free</h2><p id="installInstructions">Use your browser’s Add to Home Screen menu.</p><button class="primary" id="installButton" hidden>Install app</button></section>''')
s=s.replace('Mobile Preview 1: local planning only.','Web Preview 1: local planning only.').replace('All drafts and campaigns are saved on this device. Export a JSON backup before uninstalling.','All drafts and campaigns are saved in this browser or installed web app. Browser storage is not encrypted by UGN Marketing and may be cleared by your device. Export a JSON backup regularly and before uninstalling.')
s=s.replace('<script src="app.js"></script>','<script src="app.js"></script><script src="pwa.js"></script>')
p.write_text(s,encoding='utf-8')
fingerprint=sha256()
for p in sorted(app.iterdir()):
    if p.name!='sw.js' and p.is_file():
        fingerprint.update(p.name.encode());fingerprint.update(p.read_bytes())
p=app/'sw.js';p.write_text(p.read_text().replace('__BUILD_HASH__',fingerprint.hexdigest()[:20]),encoding='utf-8')
print('Built UGN Marketing PWA at',app)
