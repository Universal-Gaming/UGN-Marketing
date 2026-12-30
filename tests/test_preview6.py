import io,json,os,shutil,subprocess,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
from captions import srt
from social import SocialManager
from studio import Studio
from profiles import save_profiles
from fixtures import BRANDS
from writing import local_campaign,generate

class Preview6Tests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();root=Path(self.temp.name)
        self.s=Studio(root,root/'comfy',False);save_profiles(self.s.data,BRANDS);self.m=SocialManager(self.s,False)
    def tearDown(self):
        self.s.stop=True;self.s.wake.set();self.s.worker.join(2);self.temp.cleanup()
    def brief(self,**kw):
        d=dict(brand='ugn',topic='Launch',goal='Invite players',facts='Original community event.',cta='Join today',days=3,start=time.time()+3600,platforms=['discord','bluesky']);d.update(kw);return self.m.brief(d)
    def test_bulk_review_rejects_stale_and_all_or_none(self):
        posts=self.brief();group=posts[0]['group_id'];ticket,items,_=self.m.bulk_review(group)
        self.assertEqual(len(items),3);self.assertNotIn('account',json.dumps(items))
        self.m.posts[-1]['caption']='Changed content'
        with self.assertRaises(ValueError):self.m.bulk_schedule(group,ticket,True)
        self.assertTrue(all(t['status']=='draft' for p in self.m.posts for t in p['targets']))
        ticket,items,_=self.m.bulk_review(group)
        with self.assertRaises(ValueError):self.m.bulk_schedule(group,ticket,False)
        self.assertEqual(self.m.bulk_schedule(group,ticket,True),3)
        self.assertTrue(all(t['status']=='scheduled' for p in self.m.posts for t in p['targets']))
        with self.assertRaises(ValueError):self.m.bulk_schedule(group,ticket,True)
    def test_bulk_invalid_connection_blocks_every_draft(self):
        posts=self.brief();self.m.posts[-1]['targets'][0]['mode']='auto'
        with self.assertRaises(ValueError):self.m.bulk_review(posts[0]['group_id'])
        self.assertTrue(all(t['status']=='draft' for p in self.m.posts for t in p['targets']))
    def test_local_ai_all_or_none(self):
        with self.assertRaises(ValueError):self.brief(model='local:3b')
        with patch('writing.generate',return_value={'posts':[{'title':'Test','caption':'Local caption','prompt':'Scene'}]*2}):
            with self.assertRaises(ValueError):self.brief(model='local:3b',local_only_confirm=True)
        self.assertEqual(self.m.posts,[])
        with patch('writing.generate',return_value={'posts':[{'title':f'Day {i}','caption':'Local caption','prompt':'Scene'} for i in range(3)]}) as g:
            posts=self.brief(model='local:3b',local_only_confirm=True)
        self.assertEqual(len(posts),3);self.assertIn('https://example.org/ugn',posts[0]['caption']);self.assertTrue(all(p['writing_source'].startswith('local AI') for p in posts))
        self.assertTrue(all(t['status']=='draft' for p in posts for t in p['targets']))
    def test_reject_remote_alias_before_prompt(self):
        class Response:
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def read(self,*args):return json.dumps({'models':[{'name':'alias:3b','size':100000001,'remote_host':'https://example.org'}]}).encode()
        with patch('urllib.request.build_opener') as op:
            op.return_value.open.return_value=Response()
            with self.assertRaises(ValueError):generate('alias:3b','Private prompt')
            self.assertEqual(op.return_value.open.call_count,1)
    def test_srt_validation(self):
        cues=[{'start':0,'end':1.25,'text':'Welcome 🌟'},{'start':1.25,'end':3,'text':'Join us'}]
        output=srt(cues);self.assertIn('00:00:00,000 --> 00:00:01,250',output);self.assertIn('Welcome 🌟',output)
        for bad in ([dict(cues[0],end=0)], [cues[0],dict(cues[1],start=1)], [dict(cues[0],text='<b>bad</b>')], [dict(cues[0],start=float('nan'))]):
            with self.assertRaises(ValueError):srt(bad)
    def test_actual_caption_burn(self):
        ffmpeg=shutil.which('ffmpeg')
        if not ffmpeg:
            try:import imageio_ffmpeg;ffmpeg=imageio_ffmpeg.get_ffmpeg_exe()
            except ImportError:self.skipTest('FFmpeg unavailable')
        filters=subprocess.check_output([ffmpeg,'-hide_banner','-filters'],stderr=subprocess.STDOUT).decode(errors='replace')
        if ' subtitles ' not in filters:self.skipTest('FFmpeg build lacks libass subtitles')
        src=self.s.root/'video.mp4'
        subprocess.run([ffmpeg,'-hide_banner','-loglevel','error','-y','-f','lavfi','-i','color=c=purple:s=320x240:r=12','-t','1','-c:v','libx264','-pix_fmt','yuv420p',str(src)],check=True)
        raw=src.read_bytes();asset=self.m.import_video(src.name,io.BytesIO(raw),len(raw));self.m.assets[-1]['synthetic']=True
        key=self.m.burn_captions({'asset':asset,'cues':[{'start':0,'end':.9,'text':'UGN Promo'}]})
        self.assertNotEqual(key,asset);self.assertEqual(raw,self.m.asset_path(asset).read_bytes());self.assertTrue(self.m.assets[-1]['synthetic'])
        subprocess.run([ffmpeg,'-hide_banner','-loglevel','error','-i',str(self.m.asset_path(key)),'-f','null','-'],check=True)
