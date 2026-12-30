import datetime as dt,io,json,os,tempfile,time,unittest,wave,subprocess
from pathlib import Path
from unittest.mock import patch
from fixtures import BRANDS
from production import make_script,script_values,strategy,timed_voice
from timeline import timeline_values,probe
from profiles import save_profiles
from studio import Studio
from social import SocialManager
from dependencies import ffmpeg_path
from marketing import metric_row

def silent_speech(data,path):
    with wave.open(str(path),'wb') as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(16000);w.writeframes(b'\0\0'*8000)
    return .5

class Preview14Tests(unittest.TestCase):
    def manager(self,d):
        root=Path(d);s=Studio(root,root/'comfy',False);save_profiles(s.data,BRANDS);return s,SocialManager(s,False)
    def stop(self,s):s.stop=True;s.wake.set();s.worker.join(2)
    def test_script_offline_and_optional_local_model(self):
        result=make_script(BRANDS['ugn'],'New launch','Confirmed original features.','Join today')
        self.assertEqual(result['mode'],'offline template');self.assertGreaterEqual(len(result['scenes']),3)
        with patch('production.generate',return_value={'title':'Promo','scenes':[{'narration':'One','visual':'Original image'},{'narration':'Two','visual':'Original scene'}]}) as mock:
            d=make_script(BRANDS['ugn'],'Topic','Facts','Join','test:local')
            self.assertEqual(d['mode'],'local AI');mock.assert_called_once()
        with self.assertRaises(ValueError):script_values({'title':'Bad','scenes':[{'narration':'<b>One</b>','visual':'Original'},{'narration':'Two','visual':'Original'}]})
    def test_draft_move_guard_and_no_schedule(self):
        with tempfile.TemporaryDirectory() as d:
            s,m=self.manager(d)
            try:
                now=time.time()+600
                p=m.save_draft({'brand':'ugn','title':'Original','caption':'Original','due':now,'targets':[{'platform':'discord','mode':'manual'}]})
                moved=m.move_draft({'id':p['id'],'due':now+86400,'expected_due':now})
                self.assertEqual(moved['due'],now+86400);self.assertEqual(moved['targets'][0]['status'],'draft')
                with self.assertRaises(ValueError):m.move_draft({'id':p['id'],'due':now+100,'expected_due':now})
                m.schedule(p['id'],True)
                with self.assertRaises(ValueError):m.move_draft({'id':p['id'],'due':now+100,'expected_due':now+86400})
            finally:self.stop(s)
    def test_strategy_seven_manual_drafts_and_persistence(self):
        with tempfile.TemporaryDirectory() as d:
            s,m=self.manager(d)
            try:
                r=metric_row({'date':'2026-12-01','platform':'discord','campaign':'Launch','impressions':100,'clicks':4,'engagements':1,'conversions':0})
                plan=strategy(BRANDS['ugn'],'ugn','Invite members','Verified community facts','Join','Launch','Launch',[r],['discord','tiktok'])
                self.assertEqual(len(plan['plan']),7);self.assertEqual(plan['advice']['evidence']['rows'],1)
                saved=m.save_production('strategies',plan)
                with self.assertRaises(ValueError):m.strategy_create({'id':saved['id'],'confirm':False})
                created=m.strategy_create({'id':saved['id'],'confirm':True})
                self.assertEqual(len(created),7);self.assertTrue(all(t['status']=='draft' and t['mode']=='manual' for p in created for t in p['targets']))
                with self.assertRaises(ValueError):m.strategy_create({'id':saved['id'],'confirm':True})
                self.assertEqual(SocialManager(s,False).production_snapshot()['strategies'][0]['id'],saved['id'])
            finally:self.stop(s)
    def test_timed_voice_exact_sample_timings_and_files(self):
        with tempfile.TemporaryDirectory() as d:
            s,m=self.manager(d)
            try:
                with patch('narration.synthesize',side_effect=silent_speech):
                    r=m.timed_voice({'scenes':['First scene','Second scene'],'voice':'','rate':0,'mode':'audio','confirm':True})
                self.assertEqual(r['duration'],1);self.assertEqual(r['cues'][1]['start'],.5);self.assertEqual(r['cues'][1]['end'],1.)
                subs=m.narrations/Path(r['srt']).name
                self.assertIn('00:00:00,500 --> 00:00:01,000',subs.read_text())
                self.assertTrue((m.narrations/Path(r['wav']).name).exists())
                self.assertEqual(m.production_snapshot()['voiceovers'][0]['srt'],r['srt'])
                with self.assertRaises(ValueError):m.timed_voice({'confirm':True,'mode':'video','replace_audio':False})
            finally:self.stop(s)
    def test_windows_script_voice_if_voice_installed(self):
        from narration import voices
        if os.name!='nt' or not voices():self.skipTest('Windows desktop speech voice unavailable')
        with tempfile.TemporaryDirectory() as d:
            wav,srt,cues,length=timed_voice(['Hello world.','Welcome to the studio.'],'',0,Path(d))
            self.assertGreater(length,0);self.assertEqual(cues[0]['end'],cues[1]['start']);self.assertEqual(len(cues),2)
            self.assertTrue(wav.is_file() and srt.is_file())
    def test_image_batch_atomic_queue_validation(self):
        with tempfile.TemporaryDirectory() as d:
            s=Studio(Path(d),Path(d)/'comfy',False)
            self.stop(s)
            try:
                checkpoint=s.comfy/'models'/'checkpoints'/'demo.safetensors';checkpoint.parent.mkdir(parents=True);checkpoint.write_bytes(b'fake test checkpoint')
                data={'prompts':['Original scene one','Original scene two'],'checkpoint':checkpoint.name,'aspect':'small','steps':12,'confirm':True}
                with self.assertRaises(ValueError):s.submit_image_batch(data)
                s.enabled=True
                with patch('studio.req',return_value={}):
                    with self.assertRaises(ValueError):s.submit_image_batch(dict(data,prompts=['Original scene one','']))
                    self.assertEqual(s.jobs,[])
                    jobs=s.submit_image_batch(data);self.assertEqual(len(jobs),2);self.assertTrue(all(j['kind']=='image' for j in jobs))
                    self.assertNotEqual(jobs[0]['id'],jobs[1]['id'])
            finally:self.stop(s)
    def test_real_advanced_timeline_duration_and_originals(self):
        try:ff=ffmpeg_path()
        except ValueError:self.skipTest('FFmpeg unavailable')
        with tempfile.TemporaryDirectory() as d:
            s,m=self.manager(d)
            try:
                source=Path(d)/'source.mp4'
                subprocess.run([ff,'-hide_banner','-loglevel','error','-y','-f','lavfi','-i','color=c=blue:s=160x120:r=24','-f','lavfi','-i','anullsrc=r=48000:cl=stereo','-t','3','-c:v','libx264','-c:a','aac','-pix_fmt','yuv420p',str(source)],check=True,timeout=30)
                raw=source.read_bytes();key=m.import_video('source.mp4',io.BytesIO(raw),len(raw))
                c={'asset':key,'start':0,'end':2,'speed':2,'fade':.1,'effect':'mono','mute':False}
                data={'title':'Original promo','aspect':'square','clips':[c,dict(c,start=1,end=3,speed=1,fade=.2,mute=True,effect='warm')]}
                saved=m.save_timeline(data);self.assertEqual(saved['duration'],3)
                asset=m.timeline_render(dict(data,confirm=True));duration,audio=probe(ff,m.asset_path(asset));self.assertTrue(audio);self.assertAlmostEqual(duration,3,delta=.25)
                self.assertEqual(m.asset_path(key).read_bytes(),raw)
                self.assertEqual(m.production_snapshot()['timelines'][0]['title'],'Original promo')
                with self.assertRaises(ValueError):timeline_values(dict(data,clips=[dict(c,effect='movie=x')]))
                with self.assertRaises(ValueError):m.timeline_render(dict(data,clips=[dict(c,end=50)],confirm=True))
                with patch('narration.synthesize',side_effect=silent_speech):
                    r=m.timed_voice({'scenes':['First','Second'],'voice':'','rate':0,'mode':'captioned','asset':key,'confirm':True,'replace_audio':True})
                self.assertTrue(m.asset_path(r['asset']).exists());self.assertEqual(m.asset_path(key).read_bytes(),raw)
            finally:self.stop(s)
