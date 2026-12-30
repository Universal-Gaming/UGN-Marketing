"""Browser smoke test run on CI against the actual local UI."""
import shutil,sys,tempfile,threading
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import sync_playwright,expect
from studio import Studio,Handler,ThreadingHTTPServer
from social import SocialManager
from marketing import Marketing
from storyboards import Storyboards
from test_marketing import HTML
from test_preview3 import DID, URI, SESSION

ROOT=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as d:
    root=Path(d);shutil.copytree(ROOT/'web',root/'web')
    s=Studio(root,root/'comfy',False)
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler);server.studio=s
    manager=SocialManager(s,False);server.social=manager;server.marketing=Marketing(s.data);server.storyboards=Storyboards(manager,False)
    th=threading.Thread(target=server.serve_forever,daemon=True);th.start()
    try:
        with patch('marketing.fetch_page',return_value=('https://example.com/',HTML,len(HTML))), patch('social.bluesky_session',return_value=SESSION), patch('publishers.bluesky_stats',return_value={'platform':'bluesky','id':URI,'url':'https://bsky.app/profile/'+DID+'/post/3abc123','counts':{'Likes':8,'Replies':None,'Reposts':2,'Quotes':0}}), sync_playwright() as pw:
            browser=pw.chromium.launch(headless=True)
            page=browser.new_page(viewport={'width':1440,'height':900},accept_downloads=True)
            errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            page.goto(f'http://127.0.0.1:{server.server_port}/')
            expect(page.locator('#profileForm')).to_be_visible(timeout=15000)
            page.locator('#profileName').fill('Example Gaming')
            page.locator('#profileStarter').fill('An original gaming community.')
            page.locator('#profileSite').fill('https://example.com/')
            page.locator('#profileForm button[type=submit]').click()
            expect(page.locator('#profileList').get_by_text('Example Gaming',exact=True)).to_be_visible()
            page.locator('[data-tab="campaignStudio"]').first.click()
            expect(page.locator('#briefBrand')).to_contain_text('Example Gaming')
            page.locator('#briefTopic').fill('Season Launch')
            page.locator('#briefGoal').fill('Invite players')
            page.locator('#briefFacts').fill('An original community event.')
            page.locator('#briefDays').select_option('3')
            page.locator('#briefSubmit').click()
            expect(page.locator('#briefMessage')).to_contain_text('3 drafts created')
            expect(page.locator('#groupReports')).to_contain_text('Season Launch')
            expect(page.locator('#groupReports')).to_contain_text('draft 3')
            with page.expect_download() as result:page.locator('#exportGroupReports').click()
            assert result.value.suggested_filename=='ugn-campaign-reports.json'
            expect(page.locator('#storySubmit')).to_be_disabled()
            page.locator('#storySuggest').click()
            expect(page.locator('#storyScenes textarea')).to_have_count(4)
            expect(page.locator('#storyScenes textarea').first).to_have_value(__import__('re').compile('Season Launch'))
            page.locator('#storyAdd').click()
            expect(page.locator('#storyScenes textarea')).to_have_count(5)
            page.locator('[data-tab="connections"]').first.click()
            page.locator('#blueskyHandle').fill('example.bsky.social')
            page.locator('#blueskyPassword').fill('aaaa-bbbb-cccc-dddd')
            page.locator('#saveBluesky').click()
            expect(page.locator('#blueskyState')).to_have_text('Credentials saved')
            page.locator('[data-tab="seo"]').first.click()
            page.locator('#seoUrl').fill('https://example.com/')
            page.locator('#runSeo').click()
            expect(page.locator('#auditResult .audit-score')).to_have_text('100/100')
            page.locator('#utmUrl').fill('https://example.com/')
            page.locator('#utmCampaign').fill('launch')
            page.locator('#utmSource').fill('discord')
            page.locator('#utmForm button[type=submit]').click()
            expect(page.locator('#utmLinks')).to_contain_text('utm_source=discord')
            page.locator('[data-tab="analytics"]').first.click()
            page.locator('#metricCampaign').fill('Launch')
            page.locator('#metric-impressions').fill('100')
            page.locator('#metric-clicks').fill('7')
            page.locator('#metricForm button[type=submit]').click()
            expect(page.locator('#analyticsCards')).to_contain_text('7.00%')
            with page.expect_download() as result:page.locator('#exportMetrics').click()
            assert result.value.suggested_filename.endswith('.csv')
            page.locator('#statsUrl').fill('https://bsky.app/profile/'+DID+'/post/3abc123')
            page.locator('#fetchPublicStats').click()
            expect(page.locator('#publicStatsList')).to_contain_text('Likes: 8')
            expect(page.locator('#publicStatsList')).to_contain_text('Replies: Unavailable')
            page.locator('#publicStatsList').get_by_role('button',name='Monitor post').click()
            expect(page.locator('#watchList')).to_contain_text('Every 24h')
            page.locator('#watchList').get_by_role('button',name='Pause').click()
            expect(page.locator('#watchList')).to_contain_text('Paused')
            page.locator('#watchList').get_by_role('button',name='Resume').click()
            expect(page.locator('#watchList')).to_contain_text('Every 24h')
            page.locator('#watchList').get_by_role('button',name='Remove monitor').click()
            expect(page.locator('#watchList')).to_contain_text('No monitored posts yet')
            page.locator('[data-tab="planner"]').first.click()
            page.locator('#montageBox summary').click()
            expect(page.locator('#montageScenes select')).to_have_count(2)
            page.locator('#addScene').click()
            expect(page.locator('#montageScenes select')).to_have_count(3)
            page.locator('#montageScenes button').last.click()
            expect(page.locator('#montageScenes select')).to_have_count(2)
            page.locator('[data-tab="imageLab"]').first.click()
            expect(page.locator('#imageAvailability')).to_contain_text('GPU engine is off')
            expect(page.locator('#generateImage')).to_be_disabled()
            page.locator('[data-tab="graphics"]').first.click()
            page.locator('#graphicFormat').select_option('square')
            page.locator('#graphicBrand').fill('Example Gaming')
            page.locator('#graphicTitle').fill('New season launch')
            expect(page.locator('#graphicSize')).to_have_text('1080 × 1080')
            with page.expect_download() as result:page.locator('#exportGraphic').click()
            assert result.value.suggested_filename=='ugn-promo-square.png'
            from PIL import Image
            with Image.open(result.value.path()) as im:assert im.size==(1080,1080)
            page.wait_for_function("async () => (await (await fetch('/api/marketing/state')).json()).design.graphicTitle==='New season launch'")
            page.reload()
            page.locator('[data-tab="graphics"]').first.click()
            expect(page.locator('#graphicTitle')).to_have_value('New season launch')
            page.set_viewport_size({'width':390,'height':844})
            assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth + 2'), 'mobile page overflow'
            assert not errors,errors
            browser.close()
    finally:
        s.stop=True;s.wake.set();manager.stop=True;manager.wake.set();server.shutdown();server.server_close();th.join()
print('Browser smoke passed: community setup, SEO, UTM, metrics, CSV/PNG export, Bluesky connection, public statistics, Image Lab guard, persistence and mobile width.')
