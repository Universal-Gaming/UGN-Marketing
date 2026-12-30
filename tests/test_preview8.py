import io,shutil,subprocess,tempfile,time,unittest
from pathlib import Path
from studio import Studio
from social import SocialManager
from profiles import save_profiles
from fixtures import BRANDS
from videoedit import trim_settings
from narration import ffmpeg_path

class Preview8Tests(unittest.TestCase):
 def setUp(self):
    self.temp=tempfile.TemporaryDirectory();root=Path(self.temp.name)
    self.s=Studio(root,root/'comfy',False);save_profiles(self.s.data,BRANDS);self.m=SocialManager(self.s,False)
 def tearDown(self):
    self.s.stop=True;self.s.wake.set();self.s.worker.join(2);self.temp.cleanup()
 def group(self):
    return self.m.brief(dict(brand='ugn',topic='Launch',goal='Grow',facts='A community launch',cta='Join',days=3,start=time.time()+3600,platforms=['bluesky','discord']))
 def asset(self):
    raw=b'\0\0\0\x18ftypisom'+b'\0'*24
    return self.m.import_video('demo.mp4',io.BytesIO(raw),len(raw))
 def test_media_attach_only_empty_drafts(self):
    rows=self.group();group=rows[0]['group_id'];key=self.asset()
    self.m.get(rows[1]['id'])['asset']=key
    self.m.get(rows[2]['id'])['targets'][0]['mode']='auto'
    ticket,items,skipped=self.m.media_review(group,key)
    self.assertEqual([p['id'] for p in items],[rows[0]['id']]);self.assertEqual(len(skipped),2)
    with self.assertRaises(ValueError):self.m.media_attach(group,key,ticket,False)
    self.assertEqual(self.m.media_attach(group,key,ticket,True),1)
    self.assertEqual(self.m.get(rows[0]['id'])['asset'],key)
    self.assertTrue(all(t['status']=='draft' for p in self.m.posts for t in p['targets']))
 def test_media_review_stale_and_scheduled(self):
    rows=self.group();group=rows[0]['group_id'];key=self.asset()
    ticket,_,_=self.m.media_review(group,key)
    self.m.get(rows[0]['id'])['caption']='Changed'
    with self.assertRaises(ValueError):self.m.media_attach(group,key,ticket,True)
    self.m.get(rows[0]['id'])['targets'][0]['status']='scheduled'
    ticket,items,skipped=self.m.media_review(group,key)
    self.assertEqual(len(items),2);self.assertEqual(len(skipped),1)
    self.m.media_attach(group,key,ticket,True)
    self.assertFalse(self.m.get(rows[0]['id'])['asset'])
 def test_trim_invalid_settings(self):
    for x in [(0,1,.6),(1,1,0),(False,2,0),(0,241,0),(0,float('nan'),0),(-1,2,0)]:
        with self.assertRaises(ValueError):trim_settings(dict(zip(('start','end','fade'),x)))
 def test_actual_trim_with_audio_and_fades(self):
    try:ff=ffmpeg_path()
    except ValueError:self.skipTest('FFmpeg unavailable')
    src=Path(self.temp.name)/'source.mp4'
    subprocess.run([ff,'-hide_banner','-loglevel','error','-y','-f','lavfi','-i','color=c=blue:s=160x120:r=24','-f','lavfi','-i','anullsrc=r=16000:cl=mono','-t','3','-c:v','libx264','-c:a','aac','-pix_fmt','yuv420p',str(src)],check=True)
    raw=src.read_bytes();key=self.m.import_video(src.name,io.BytesIO(raw),len(raw))
    with self.assertRaises(ValueError):self.m.trim_video({'asset':key,'start':0,'end':4,'fade':0})
    result=self.m.trim_video({'asset':key,'start':.5,'end':2.5,'fade':.25})
    self.assertNotEqual(key,result);self.assertEqual(self.m.asset_path(key).read_bytes(),raw)
    info=subprocess.run([ff,'-hide_banner','-i',str(self.m.asset_path(result))],capture_output=True).stderr.decode(errors='replace')
    self.assertIn('Duration: 00:00:02.',info);self.assertIn('Audio:',info)
    subprocess.run([ff,'-hide_banner','-loglevel','error','-i',str(self.m.asset_path(result)),'-f','null','-'],check=True)
