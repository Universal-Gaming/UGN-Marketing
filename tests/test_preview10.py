import io,json,tempfile,time,unittest,urllib.parse,subprocess
from pathlib import Path
from unittest.mock import patch
from meta_publish import facebook_credentials,instagram_credentials,facebook_publish,instagram_publish,GRAPH,UPLOAD
from publishers import PublishRejected,PublishUncertain
from templates import validate_template,render_template
from dependencies import ffmpeg_path
from social import SocialManager
from studio import Studio
from fixtures import BRANDS
from profiles import save_profiles
TOKEN='metaTestToken'+'A'*40
FB={'id':'123','token':TOKEN,'name':'Example Page'}
IG={'page':'123','id':'456','token':TOKEN,'name':'example'}
PAGE={'id':'123','name':'Example Page','category':'Gaming'}
LINKED={'id':'123','instagram_business_account':{'id':'456','username':'example'}}
PROMO={'preset':'launch','aspect':'square','title':'Season launch','highlight':'Explore the community','cta':'Join today'}
POST={'title':'Launch','synthetic':True}
def resp(d):return (d,{})
class Preview10Tests(unittest.TestCase):
 def test_facebook_page_identity_text_and_reel(self):
    with patch('meta_publish.request',side_effect=[resp(PAGE),resp({'id':'123_999'})]) as req:
        self.assertEqual(facebook_publish(FB,POST,'Hello',None)['id'],'123_999')
        self.assertTrue(req.call_args.kwargs['publish'])
    with patch('meta_publish.request',return_value=resp({'id':'123','name':'Personal'})):
        with self.assertRaises(PublishRejected):facebook_credentials('123',TOKEN)
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)/'clip.mp4';p.write_bytes(b'\0\0\0\x18ftypisom'+b'\0'*24)
        ready={'status':{'video_status':'ready','publishing_phase':{'status':'complete'}}}
        with patch('meta_publish.request',side_effect=[resp(PAGE),resp({'video_id':'999','upload_url':'https://evil.invalid/'}),resp({'success':True}),resp({'success':True}),resp(ready)]) as req:
            self.assertEqual(facebook_publish(FB,POST,'Hello',p)['id'],'999')
            self.assertEqual(req.call_args_list[2].args[0],UPLOAD+'/video-upload/v27.0/999')
            params=urllib.parse.parse_qs(req.call_args_list[3].args[2].decode());self.assertEqual(params['is_ai_generated'],['true'])
            self.assertTrue(req.call_args_list[3].kwargs['publish'])
 def test_instagram_linked_identity_upload_poll_and_publish(self):
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)/'clip.mp4';p.write_bytes(b'\0\0\0\x18ftypisom'+b'\0'*24)
        with patch('meta_publish.request',side_effect=[resp(LINKED),resp({'id':'789','uri':'https://evil.invalid/'}),resp({'success':True}),resp({'status_code':'IN_PROGRESS'}),resp({'status_code':'FINISHED'}),resp({'id':'111'})]) as req,patch('meta_publish.time.sleep'):
            self.assertEqual(instagram_publish(IG,POST,'Hello',p)['id'],'111')
            self.assertEqual(req.call_args_list[2].args[0],UPLOAD+'/ig-api-upload/v27.0/789')
            self.assertIn('is_ai_generated=true',req.call_args_list[1].args[2].decode())
            self.assertTrue(req.call_args.kwargs['publish'])
        with patch('meta_publish.request',side_effect=[resp(LINKED),resp({'id':'789'}),resp({'success':True}),resp({'status_code':'ERROR'})]) as req:
            with self.assertRaises(PublishRejected):instagram_publish(IG,POST,'Hello',p)
            self.assertEqual(req.call_count,4)
 def test_meta_uncertain_never_retries(self):
    with patch('meta_publish.request',side_effect=[resp(PAGE),resp({})]) as req:
        with self.assertRaises(PublishUncertain):facebook_publish(FB,POST,'Hello',None)
        self.assertEqual(req.call_count,2)
 def test_template_validation(self):
    for changes in ({'title':'{invalid}'},{'highlight':'x'*121},{'cta':''},{'preset':'invalid'}):
        with self.assertRaises(ValueError):validate_template(dict(PROMO,**changes))
 def test_real_template_and_campaign_auto_modes(self):
    try:ff=ffmpeg_path()
    except ValueError:self.skipTest('FFmpeg unavailable')
    with tempfile.TemporaryDirectory() as d:
        root=Path(d);s=Studio(root,root/'comfy',False);save_profiles(s.data,BRANDS);m=SocialManager(s,False)
        try:
            with patch('social.facebook_credentials',return_value=FB),patch('social.instagram_credentials',return_value=IG):
                m.connect_text_social('ugn','facebook',{'page':'123','token':TOKEN});m.connect_text_social('ugn','instagram',{'page':'123','token':TOKEN})
            self.assertNotIn(TOKEN,json.dumps(m.snapshot()))
            data=dict(brand='ugn',topic='Launch',goal='Community',facts='New season',cta='Join today',days=3,start=time.time()+3600,platforms=['instagram','facebook','bluesky'],promo=PROMO,auto_modes=True)
            rows=m.brief(data);self.assertEqual(len(rows),3)
            self.assertEqual(len(set(p['asset'] for p in rows)),1)
            self.assertTrue(all(not p['synthetic'] for p in rows))
            self.assertEqual([t['mode'] for t in rows[0]['targets']],['auto','auto','manual'])
            self.assertTrue(all(t['status']=='draft' for p in rows for t in p['targets']))
            src=m.asset_path(rows[0]['asset']);self.assertTrue(src.is_file())
            info=subprocess.run([ff,'-hide_banner','-i',str(src)],capture_output=True,timeout=20).stderr.decode(errors='replace')
            self.assertIn('Duration: 00:00:12.',info);self.assertNotIn('Audio:',info);self.assertIn('720x720',info)
            # Check that each card renders unique visual content, not merely a flat background.
            from hashlib import sha256
            frames=[]
            for t in (2,6,10):
                frames.append(sha256(subprocess.check_output([ff,'-hide_banner','-loglevel','error','-ss',str(t),'-i',str(src),'-frames:v','1','-f','image2pipe','-vcodec','png','-'],timeout=30)).hexdigest())
            self.assertEqual(len(set(frames)),3)
            ticket,items,_=m.bulk_review(rows[0]['group_id']);self.assertIn('@example',items[0]['targets'][0]['destination'])
            m.bulk_schedule(rows[0]['group_id'],ticket,True)
            with patch('social.instagram_publish',return_value={'id':'1','url':'','detail':'Confirmed'}) as ig,patch('social.facebook_publish',return_value={'id':'2','url':'','detail':'Confirmed'}) as fb:
                for i in range(4):m.tick(rows[0]['due']+i+1)
                ig.assert_called_once();fb.assert_called_once()
        finally:s.stop=True;s.wake.set();s.worker.join(2)
