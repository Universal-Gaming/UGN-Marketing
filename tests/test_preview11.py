import io,json,tempfile,time,unittest,subprocess
from pathlib import Path
from unittest.mock import patch
from tiktok_upload import chunks,credentials,inbox,upload_url
from publishers import PublishRejected,PublishUncertain
from marketing import campaign_performance,metric_row
from profiles import save_profiles
from social import SocialManager
from studio import Studio
from fixtures import BRANDS
from dependencies import ffmpeg_path

TOKEN='act.example'+'x'*35
CFG={'id':'test-open-id','name':'Example TikTok','token':TOKEN}
URL='https://open-upload.tiktokapis.com/video/?upload_id=1&upload_token=test'
def result(data):return (dict(data=data,error={'code':'ok'}),{})
class Preview11Tests(unittest.TestCase):
 def test_chunk_boundaries_and_host_guard(self):
    for size in (12,4_999_999,64_000_000,64_000_001,100*1024*1024):
        chunk,rr=chunks(size);self.assertEqual(rr[0][0],0);self.assertEqual(rr[-1][1],size)
        self.assertEqual(len(rr),size//chunk);self.assertTrue(all(b-a<=128_000_000 for a,b in rr))
    for url in ('http://open-upload.tiktokapis.com/video/?a=b','https://example.com/video/?a=b','https://open-upload.tiktokapis.com@evil.invalid/video/?a=b'):
        with self.assertRaises(PublishRejected):upload_url(url)
 def test_tiktok_inbox_identity_transfer_and_confirmation(self):
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)/'demo.mp4';raw=b'\0\0\0\x18ftypisom'+b'\0'*24;p.write_bytes(raw)
        with patch('tiktok_upload.request',side_effect=[result({'user':{'open_id':CFG['id'],'display_name':CFG['name']}}),result({'publish_id':'v_inbox_file~v2.123','upload_url':URL}),result({'status':'SEND_TO_USER_INBOX'})]) as req,patch('tiktok_upload.put') as put:
            r=inbox(CFG,p);self.assertEqual(r['id'],'v_inbox_file~v2.123');self.assertIn('Finish editing',r['detail'])
            body=json.loads(req.call_args_list[1].args[2]);self.assertEqual(body['source_info']['video_size'],len(raw))
            put.assert_called_once_with(URL,raw,0,len(raw),len(raw));self.assertNotIn(TOKEN,json.dumps(r))
        with patch('tiktok_upload.request',side_effect=[result({'user':{'open_id':'different','display_name':'Other'}})]) as req:
            with self.assertRaises(PublishRejected):inbox(CFG,p)
            self.assertEqual(req.call_count,1)
 def test_starter_once_and_inbox_not_published(self):
    with tempfile.TemporaryDirectory() as d:
        root=Path(d);s=Studio(root,root/'comfy',False);save_profiles(s.data,BRANDS);m=SocialManager(s,False)
        try:
            posts=m.starter_campaign('ugn');self.assertEqual(len(posts),3);self.assertTrue(all(t['status']=='draft' for p in posts for t in p['targets']))
            with self.assertRaises(ValueError):m.starter_campaign('ugn')
            with patch('social.tiktok_credentials',return_value=CFG):m.connect_text_social('ugn','tiktok',{'token':TOKEN})
            self.assertNotIn(TOKEN,json.dumps(m.snapshot()))
            raw=b'\0\0\0\x18ftypisom'+b'\0'*24;key=m.import_video('video.mp4',io.BytesIO(raw),len(raw))
            p=m.get(posts[0]['id']);p['asset']=key;p['targets'][1]['status']='manual_ready'
            dest=m.text_destination('ugn','tiktok');data={'id':p['id'],'destination':dest,'confirm':True}
            with self.assertRaises(ValueError):m.send_tiktok(dict(data,confirm=False))
            with patch('social.tiktok_inbox',return_value={'id':'upload_123','url':'','detail':'Inbox confirmed'}) as send:
                m.send_tiktok(data);self.assertEqual(p['targets'][1]['status'],'manual_ready');self.assertEqual(p['targets'][1]['receipt']['id'],'upload_123')
                with self.assertRaises(ValueError):m.send_tiktok(data)
                send.assert_called_once()
            m.mark_manual(p['id'],'tiktok');self.assertEqual(p['targets'][1]['status'],'published_manual')
        finally:s.stop=True;s.wake.set();s.worker.join(2)
 def test_performance_reports_missing_prior_and_weighted_rates(self):
    def row(day,platform,imp,click,conv):return metric_row({'date':day,'platform':platform,'campaign':'Launch','impressions':imp,'clicks':click,'engagements':0,'conversions':conv})
    rr=[row('2026-12-28','discord',100,10,2),row('2026-12-29','discord',300,15,3),row('2026-12-26','discord',200,10,1),row('2026-12-29','tiktok',0,0,0)]
    report=campaign_performance(rr,'Launch','2026-12-28','2026-12-30')
    self.assertEqual(report['overall']['current']['totals']['ctr'],6.25);self.assertEqual(report['overall']['current']['totals']['conversion_per_click'],20)
    self.assertEqual(report['overall']['change']['impressions'],200);self.assertEqual(report['overall']['previous']['days'],1)
    self.assertIsNone(report['daily'][2]['measurement']['totals'])
    tt=next(x for x in report['platforms'] if x['platform']=='tiktok');self.assertIsNone(tt['previous']['totals']);self.assertIsNone(tt['change'])
    with self.assertRaises(ValueError):campaign_performance(rr,'Launch','2026-12-30','2026-12-28')
 def test_real_branded_bookends_preserve_source_audio(self):
    try:ff=ffmpeg_path()
    except ValueError:self.skipTest('FFmpeg unavailable')
    with tempfile.TemporaryDirectory() as d:
        root=Path(d);s=Studio(root,root/'comfy',False);m=SocialManager(s,False)
        try:
            src=root/'source.mp4'
            subprocess.run([ff,'-hide_banner','-loglevel','error','-nostdin','-y','-f','lavfi','-i','color=c=blue:s=160x120:r=24','-f','lavfi','-i','anullsrc=r=48000:cl=stereo','-t','1','-c:v','libx264','-c:a','aac','-pix_fmt','yuv420p',str(src)],check=True,timeout=30)
            raw=src.read_bytes();key=m.import_video(src.name,io.BytesIO(raw),len(raw))
            data={'asset':key,'title':'Example Studio','highlight':'Welcome','cta':'Join today','preset':'milestone','aspect':'square','placement':'both'}
            result=m.branded_video(data);p=m.asset_path(result)
            info=subprocess.run([ff,'-hide_banner','-i',str(p)],capture_output=True,timeout=20).stderr.decode(errors='replace')
            self.assertIn('Duration: 00:00:09.',info);self.assertIn('Audio:',info);self.assertEqual(m.asset_path(key).read_bytes(),raw)
            self.assertEqual(m.assets[-1]['type'],'Branded MP4')
        finally:s.stop=True;s.wake.set();s.worker.join(2)
