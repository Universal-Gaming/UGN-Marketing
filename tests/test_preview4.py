import io,json,os,shutil,subprocess,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
from credentials import private_read,private_write
from marketing import Marketing
from social import SocialManager
from studio import Studio
from test_preview3 import URI,DID

class Preview4Tests(unittest.TestCase):
    def test_credential_roundtrip_and_legacy(self):
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/'private'/'test.json';secret={'token':'fake-secret-123456'}
            private_write(path,secret)
            self.assertEqual(private_read(path),secret)
            if os.name=='nt':
                self.assertNotIn(secret['token'],path.read_text())
                self.assertEqual(json.loads(path.read_text())['format'],'windows-dpapi-v1')
            else:self.assertEqual(path.stat().st_mode&0o777,0o600)
            path.write_text(json.dumps(secret))
            self.assertEqual(private_read(path),secret)
            if os.name=='nt':self.assertNotIn(secret['token'],path.read_text())
    def test_watch_schedule_pause_error_and_persistence(self):
        with tempfile.TemporaryDirectory() as root:
            m=Marketing(root)
            original={'platform':'bluesky','id':URI,'url':'https://bsky.app/profile/'+DID+'/post/3abc123','counts':{'Likes':8}}
            with patch('publishers.bluesky_stats',side_effect=lambda url:dict(original,counts={'Likes':8})) as fetch:
                m.public_stats({'platform':'bluesky','url':original['url'],'label':'Launch'})
                with self.assertRaises(ValueError):m.add_watch({'platform':'bluesky','id':URI,'hours':0})
                m.add_watch({'platform':'bluesky','id':URI,'hours':1})
                with self.assertRaises(ValueError):m.add_watch({'platform':'bluesky','id':URI,'hours':1})
                w=m.snapshot()['watches'][0];due=w['next_at']
                m.monitor_tick(due-1);self.assertEqual(fetch.call_count,1)
                m.monitor_tick(due);m.monitor_tick(due+1);self.assertEqual(fetch.call_count,2)
                self.assertEqual(len(m.snapshot()['public_stats']),2)
                self.assertEqual(Marketing(root).snapshot()['watches'][0]['next_at'],due+3600)
                m.manage_watch({'id':w['id'],'action':'pause'});m.monitor_tick(due+3700);self.assertEqual(fetch.call_count,2)
                m.manage_watch({'id':w['id'],'action':'resume'})
            with patch('publishers.bluesky_stats',side_effect=ValueError('unavailable')) as bad:
                upcoming=m.snapshot()['watches'][0]['next_at'];m.monitor_tick(upcoming);m.monitor_tick(upcoming+1);bad.assert_called_once()
            self.assertTrue(m.snapshot()['watches'][0]['last_error'])
            m.manage_watch({'id':w['id'],'action':'remove'});self.assertEqual(m.snapshot()['watches'],[])
    def test_youtube_watch_requires_remembered_key(self):
        with tempfile.TemporaryDirectory() as root:
            m=Marketing(root)
            with self.assertRaises(ValueError):m.add_watch({'platform':'youtube','id':'abcdefghijk','hours':1})
    def test_actual_montage(self):
        ffmpeg=shutil.which('ffmpeg')
        if not ffmpeg:
            try:import imageio_ffmpeg;ffmpeg=imageio_ffmpeg.get_ffmpeg_exe()
            except ImportError:self.skipTest('FFmpeg unavailable')
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);s=Studio(root,root/'comfy',False);m=SocialManager(s,False)
            try:
                ids=[];originals=[]
                for i,(color,dim) in enumerate([('purple','96x64'),('cyan','64x96')]):
                    src=root/f'input{i}.mp4'
                    subprocess.run([ffmpeg,'-hide_banner','-loglevel','error','-y','-f','lavfi','-i',f'color=c={color}:s={dim}:r=8','-t','0.5','-c:v','libx264','-pix_fmt','yuv420p',str(src)],check=True)
                    raw=src.read_bytes();ids.append(m.import_video(src.name,io.BytesIO(raw),len(raw)));originals.append(raw)
                m.assets[0]['synthetic']=True
                with self.assertRaises(ValueError):m.montage({'assets':ids[:1],'aspect':'wide','title':'Promo'})
                out=m.montage({'assets':ids,'aspect':'wide','title':'Promo'})
                dest=m.asset_path(out);self.assertTrue(dest.is_file());self.assertTrue(m.assets[-1]['synthetic'])
                self.assertEqual(m.assets[-1]['type'],'Assembled promo')
                self.assertEqual([m.asset_path(a).read_bytes() for a in ids],originals)
                subprocess.run([ffmpeg,'-hide_banner','-loglevel','error','-i',str(dest),'-f','null','-'],check=True)
                ffprobe=shutil.which('ffprobe')
                if ffprobe:
                    info=json.loads(subprocess.check_output([ffprobe,'-v','error','-show_streams','-show_format','-of','json',str(dest)]))
                    self.assertEqual(len(info['streams']),1);self.assertEqual(info['streams'][0]['width'],1280)
                    self.assertAlmostEqual(float(info['format']['duration']),1,delta=.15)
            finally:s.stop=True;s.wake.set();s.worker.join(3)
