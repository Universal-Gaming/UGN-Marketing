"""Verify nested GitHub Pages paths, offline reload, local state and backup round-trip."""
import json, pathlib, tempfile, threading, functools, http.server, sys
from playwright.sync_api import sync_playwright, expect

root=pathlib.Path(sys.argv[1]).resolve()
# Simulate the project-site subdirectory, not a root-level deployment.
with tempfile.TemporaryDirectory() as temp:
    import shutil
    target=pathlib.Path(temp)/'UGN-Marketing'
    shutil.copytree(root,target)
    server=http.server.ThreadingHTTPServer(('127.0.0.1',0),functools.partial(http.server.SimpleHTTPRequestHandler,directory=temp))
    threading.Thread(target=server.serve_forever,daemon=True).start()
    url=f'http://127.0.0.1:{server.server_port}/UGN-Marketing/app/'
    with sync_playwright() as p:
        for engine in (p.chromium,p.webkit):
            browser=engine.launch()
            context=browser.new_context(viewport={'width':390,'height':844},accept_downloads=True)
            page=context.new_page(); errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.goto(url)
            expect(page.get_by_text('Offline ready · data stays on this device')).to_be_visible(timeout=30000)
            assert page.evaluate("navigator.serviceWorker.controller!==null")
            assert page.evaluate("navigator.serviceWorker.ready.then(r=>r.scope.endsWith('/UGN-Marketing/app/'))")
            manifest=page.request.get(url+'manifest.webmanifest').json()
            assert manifest['display']=='standalone' and manifest['scope']=='./'
            for icon in manifest['icons']: assert page.request.get(url+icon['src']).ok
            nav=page.get_by_role('navigation')
            nav.get_by_role('button',name='Campaigns',exact=True).click()
            page.get_by_label('Campaign name').fill('Community Launch')
            page.get_by_label('Goal').fill('Welcome new members')
            page.get_by_label('Start date').fill('2027-01-02')
            page.get_by_role('button',name='Save campaign').click()
            expect(page.get_by_role('heading',name='Community Launch')).to_be_visible()
            context.set_offline(True);page.reload(wait_until='load')
            expect(page.get_by_text('Offline ready · data stays on this device')).to_be_visible(timeout=15000)
            nav.get_by_role('button',name='Posts',exact=True).click()
            page.get_by_label('Title').fill('Offline draft')
            page.get_by_label('Caption').fill('Hello, UGN community.')
            page.locator('#postCampaign').select_option(label='Community Launch')
            page.get_by_label('Planned date').fill('2027-01-02')
            page.get_by_role('button',name='Save post').click()
            page.reload(wait_until='load')
            nav.get_by_role('button',name='Calendar',exact=True).click()
            expect(page.get_by_role('heading',name='Offline draft')).to_be_visible()
            nav.get_by_role('button',name='Brand',exact=True).click()
            page.get_by_label('Community name').fill('UGN Offline')
            page.get_by_role('button',name='Save brand kit').click()
            expect(page.get_by_role('heading',name='UGN Offline')).to_be_visible()
            with page.expect_download() as download:page.get_by_role('button',name='Export backup').click()
            backup=download.value.path()
            data=json.loads(backup.read_text())
            assert data['brand']['name']=='UGN Offline' and data['posts'][0]['title']=='Offline draft'
            page.once('dialog',lambda d:d.accept())
            data['brand']['name']='Imported brand'
            page.locator('#importBackup').set_input_files({'name':'test.json','mimeType':'application/json','buffer':json.dumps(data).encode()})
            expect(page.get_by_text('Backup imported.')).to_be_visible()
            expect(page.get_by_role('heading',name='Imported brand')).to_be_visible()
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+2')
            assert not errors,errors
            context.close();browser.close()
            print(engine.name+': scoped installation assets, offline reload, campaign/post persistence, JSON backup round-trip passed')
    server.shutdown()
