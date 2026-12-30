import datetime as dt,io,json,tempfile,unittest,subprocess,time
from pathlib import Path
from unittest.mock import patch,MagicMock
from fixtures import BRANDS
from growth import kit_values,content_ideas
from marketing import Marketing,metric_row
from extra_publish import linkedin_credentials,linkedin_publish,slack_credentials,slack_publish
from publishers import PublishRejected,PublishUncertain
from profiles import save_profiles
from studio import Studio
from social import SocialManager
from dependencies import ffmpeg_path

TOKEN='exampleToken'+'x'*30
LI={'id':'member123','name':'Example Member','token':TOKEN}
SLACK='https://hooks.slack.com/services/'+'/'.join(('T'+str(0)*8,'B'+str(0)*8,'X'*24))
class Preview12Tests(unittest.TestCase):
    def test_brand_kit_isolated_and_validated(self):
        with tempfile.TemporaryDirectory() as d:
            m=Marketing(d)
            kit={'name':'Example','tagline':'Original','cta':'Join','theme':'cosmic','colors':['#000000','#111111','#222222','#ffffff'],'logo':''}
            m.save_kit('one',kit)
            self.assertEqual(Marketing(d).snapshot()['brand_kits']['one'],kit)
            self.assertNotIn('two',m.snapshot()['brand_kits'])
            for bad in ({'colors':['url(x)']*4},{'logo':'https://example.com/logo.png'},{'theme':'unknown'}):
                with self.assertRaises(ValueError):kit_values(dict(kit,**bad))
    def test_week_reports_local_snapshot_and_refresh(self):
        with tempfile.TemporaryDirectory() as d:
            m=Marketing(d);today=dt.date(2026,12,30)
            self.assertIsNone(m.weekly_report(today))
            r={'date':'2026-12-24','platform':'linkedin','campaign':'Example','impressions':100,'clicks':10,'engagements':3,'conversions':1}
            m.record([r]);w=m.weekly_report(today)
            self.assertEqual(w['start'],'2026-12-21');self.assertEqual(w['end'],'2026-12-27')
            self.assertEqual(w['performance']['overall']['current']['totals']['impressions'],100);self.assertIsNone(w['performance']['overall']['previous']['totals'])
            m.record([dict(r,impressions=200)])
            self.assertEqual(m.weekly_report(today),w)
            self.assertEqual(m.weekly_report(today,True)['performance']['overall']['current']['totals']['impressions'],200)
            self.assertEqual(len(Marketing(d).snapshot()['weekly_reports']),1)
    def test_content_ideas_template_and_local_ai(self):
        r=metric_row({'date':'2026-12-24','platform':'slack','campaign':'Example','impressions':100,'clicks':10,'engagements':3,'conversions':1})
        d=content_ideas(BRANDS['ugn'],[r],'','Invite');self.assertEqual(d['measurement']['rows'],0);self.assertEqual(len(d['ideas']),3)
        sample={'title':'Title','format':'Text','hook':'Hook','action':'Review'}
        with patch('growth.generate',return_value={'ideas':[sample]*3}) as model:
            a=content_ideas(BRANDS['ugn'],[r],'Example','Invite','test:local')
            self.assertEqual(a['mode'],'local AI');self.assertEqual(a['measurement']['rows'],1);model.assert_called_once()
        with patch('growth.generate',return_value={'ideas':[]}):
            with self.assertRaises(ValueError):content_ideas(BRANDS['ugn'],[r],'Example','Invite','test:local')
    def test_linkedin_verified_public_share_and_uncertain(self):
        with patch('extra_publish.request',side_effect=[({'sub':'member123','name':'Example Member'},{}),({}, {'X-RestLi-Id':'urn:li:share:123'})]) as req:
            receipt=linkedin_publish(LI,'Hello',None)
            self.assertEqual(receipt['id'],'urn:li:share:123')
            payload=json.loads(req.call_args_list[1].args[2]);self.assertEqual(payload['visibility']['com.linkedin.ugc.MemberNetworkVisibility'],'PUBLIC')
            self.assertEqual(payload['author'],'urn:li:person:member123')
        with patch('extra_publish.request',side_effect=[({'sub':'other','name':'Other'}, {})]) as req:
            with self.assertRaises(PublishRejected):linkedin_publish(LI,'Hello',None)
            self.assertEqual(req.call_count,1)
        with patch('extra_publish.request',side_effect=[({'sub':'member123','name':'Example Member'},{}),({}, {})]):
            with self.assertRaises(PublishUncertain):linkedin_publish(LI,'Hello',None)
    def test_slack_webhook_receipt_and_guard(self):
        for bad in (SLACK.replace('hooks.slack.com','evil.invalid'),SLACK+'?secret=1'):
            with self.assertRaises(ValueError):slack_credentials(bad,'Example')
        cfg=slack_credentials(SLACK,'Workspace / announcements');self.assertEqual(cfg['name'],'Workspace / announcements')
        with patch('extra_publish.OPENER.open') as req:
            r=req.return_value.__enter__.return_value;r.status=200;r.read.return_value=b'ok'
            self.assertIn('confirmed',slack_publish(cfg,'<!channel>',None)['detail'])
            payload=json.loads(req.call_args.args[0].data);self.assertNotIn('<!channel>',payload['text']);self.assertFalse(payload['mrkdwn'])
            r.read.return_value=b'unknown'
            with self.assertRaises(PublishUncertain):slack_publish(cfg,'hello',None)
    def test_scheduler_new_connections_and_manual_pinterest(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);s=Studio(root,root/'comfy',False);save_profiles(s.data,BRANDS);m=SocialManager(s,False)
            try:
                with patch('social.linkedin_credentials',return_value=LI):m.connect_text_social('ugn','linkedin',{'token':TOKEN})
                m.connect_text_social('ugn','slack',{'token':SLACK,'label':'Example / news'})
                self.assertNotIn(TOKEN,json.dumps(m.snapshot()));self.assertNotIn(SLACK,json.dumps(m.snapshot()))
                p=m.save_draft({'brand':'ugn','title':'Test','caption':'Test caption','due':time.time()+5,'targets':[{'platform':'linkedin','mode':'auto'},{'platform':'slack','mode':'auto'},{'platform':'pinterest','mode':'manual'}]})
                m.schedule(p['id'],True)
                with patch('social.linkedin_publish',return_value={'id':'123','url':'','detail':'confirmed'}) as li,patch('social.slack_publish',return_value={'id':'','url':'','detail':'confirmed'}) as sl:
                    for _ in range(3):m.tick(time.time()+10)
                    li.assert_called_once();sl.assert_called_once()
                self.assertEqual([t['status'] for t in m.get(p['id'])['targets']],['published','published','manual_ready'])
            finally:s.stop=True;s.wake.set();s.worker.join(2)
    def test_real_video_effect_preserves_audio_and_source(self):
        try:ff=ffmpeg_path()
        except ValueError:self.skipTest('FFmpeg unavailable')
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);s=Studio(root,root/'comfy',False);m=SocialManager(s,False)
            try:
                p=root/'source.mp4'
                subprocess.run([ff,'-hide_banner','-loglevel','error','-y','-f','lavfi','-i','color=c=blue:s=160x120:r=24','-f','lavfi','-i','anullsrc=r=48000:cl=stereo','-t','1','-c:v','libx264','-c:a','aac','-pix_fmt','yuv420p',str(p)],check=True,timeout=30)
                raw=p.read_bytes();asset=m.import_video('source.mp4',io.BytesIO(raw),len(raw))
                result=m.effect_video({'asset':asset,'style':'mono'})
                self.assertNotEqual(asset,result);self.assertEqual(m.asset_path(asset).read_bytes(),raw)
                info=subprocess.run([ff,'-hide_banner','-i',str(m.asset_path(result))],capture_output=True,timeout=15).stderr.decode(errors='replace')
                self.assertIn('Audio:',info);self.assertIn('Video:',info)
                with self.assertRaises(ValueError):m.effect_video({'asset':asset,'style':'movie=/tmp/x'})
            finally:s.stop=True;s.wake.set();s.worker.join(2)
