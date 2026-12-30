"""Produce the Pages PWA from the same local-only mobile planner used in native builds."""
from pathlib import Path
from hashlib import sha256
import shutil, sys, os, json, html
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
s=s.replace('UGN STUDIOS · Mobile Preview 2','UGN STUDIOS · Web Preview 2')
s=s.replace('<section id="home" class="page">','''<section id="home" class="page"><p id="offlineStatus" class="offline-status" role="status">Preparing offline access…</p><section id="installPanel" class="install-panel"><h2>Install UGN Marketing free</h2><p id="installInstructions">Use your browser’s Add to Home Screen menu.</p><button class="primary" id="installButton" hidden>Install app</button></section>''')
s=s.replace('Mobile Preview 2: local planning only.','Web Preview 2: local planning only.').replace('All drafts and campaigns are saved on this device. Export a JSON backup before uninstalling.','All drafts and campaigns are saved in this browser or installed web app. Browser storage is not encrypted by UGN Marketing and may be cleared by your device. Export a JSON backup regularly and before uninstalling.')
s=s.replace('<script src="app.js"></script>','<script src="app.js"></script><script src="pwa.js"></script>')
p.write_text(s,encoding='utf-8')
fingerprint=sha256()
for p in sorted(app.iterdir()):
    if p.name!='sw.js' and p.is_file():
        fingerprint.update(p.name.encode());fingerprint.update(p.read_bytes())
p=app/'sw.js';p.write_text(p.read_text().replace('__BUILD_HASH__',fingerprint.hexdigest()[:20]),encoding='utf-8')
print('Built UGN Marketing PWA at',app)

# The configured GitHub Pages URL supplies the canonical origin, including any custom domain.
base=os.environ.get('SITE_ORIGIN','https://universal-gaming.github.io/UGN-Marketing/').rstrip('/')+'/'
for filename, route, title, desc in (
    ('index.html','','UGN Marketing | Free Local Social Media Management by UGN Studios','Free local-first marketing tools for communities: plan posts, manage campaigns, design graphics, track results and install on your device.'),
    ('guide.html','guide.html','UGN Marketing Setup & Installation Guide','Install UGN Marketing on Windows, Linux, Android, iPhone and iPad. Learn about offline access, local backups and community marketing.')):
    page=target/filename
    content=page.read_text(encoding='utf-8')
    import re
    content=re.sub(r'<title>.*?</title>',f'<title>{html.escape(title)}</title>',content)
    content=re.sub(r'<meta name="description" content="[^"]*">',f'<meta name="description" content="{html.escape(desc)}">',content)
    content=re.sub(r'<meta property="og:[^"]+" content="[^"]*">','',content)
    tags=f'<link rel="canonical" href="{base+route}"><meta name="robots" content="index,follow"><meta property="og:type" content="website"><meta property="og:site_name" content="UGN Studios"><meta property="og:title" content="{html.escape(title)}"><meta property="og:description" content="{html.escape(desc)}"><meta property="og:url" content="{base+route}"><meta property="og:image" content="{base}ugn-studios.jpeg"><meta name="twitter:card" content="summary_large_image"><meta name="twitter:title" content="{html.escape(title)}"><meta name="twitter:description" content="{html.escape(desc)}"><meta name="twitter:image" content="{base}ugn-studios.jpeg">'
    if not route:
        schema={"@context":"https://schema.org","@type":"SoftwareApplication","name":"UGN Marketing","url":base,"applicationCategory":"BusinessApplication","operatingSystem":"Windows, Linux, Android, iOS (web app)","description":desc,"offers":{"@type":"Offer","price":"0","priceCurrency":"USD"},"publisher":{"@type":"Organization","name":"UGN Studios","url":"https://studios.universalgaming.us/"}}
        tags+='<script type="application/ld+json">'+json.dumps(schema)+'</script>'
    page.write_text(content.replace('</head>',tags+'</head>'),encoding='utf-8')
(target/'sitemap.xml').write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'+''.join('<url><loc>'+html.escape(base+route)+'</loc></url>' for route in ('','guide.html'))+'</urlset>\n',encoding='utf-8')
(target/'robots.txt').write_text('User-agent: *\nAllow: /\nSitemap: '+base+'sitemap.xml\n',encoding='utf-8')
