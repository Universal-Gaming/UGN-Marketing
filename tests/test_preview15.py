import os,tempfile,time,unittest,subprocess,zipfile
from pathlib import Path
from unittest.mock import patch
from fixtures import BRANDS
from test_preview14 import silent_speech
import test_preview14
from production import strategy
from marketing import metric_row,advanced_dashboard
from dependencies import ffmpeg_path
from timeline import probe
from model_setup import extract_whisper,sha,start,whisper_ready,ROOT
from speech_to_text import transcribe
from narration import synthesize

class Preview15Tests(unittest.TestCase):
    manager=test_preview14.Preview14Tests.manager
    stop=test_preview14.Preview14Tests.stop
    def test_30_day_campaign(self):
        with tempfile.TemporaryDirectory() as d:
            s,m=self.manager(d)
            try:
                plan=strategy(BRANDS['ugn'],'ugn','Invite members','Confirmed facts','Join','Launch','',[],['discord'],days=30)
                self.assertEqual(len(plan['plan']),30)
                rows=m.strategy_create({'id':m.save_production('strategies',plan)['id'],'confirm':True})
                self.assertEqual(len(rows),30);self.assertEqual(len({p['title'] for p in rows}),30)
                self.assertTrue(all(t['status']=='draft' and t['mode']=='manual' for p in rows for t in p['targets']))
                self.assertEqual(rows[-1]['due']-rows[0]['due'],29*86400)
            finally:self.stop(s)
    def test_advanced_analytics(self):
        def row(day,platform,campaign,impressions):return metric_row(dict(date=day,platform=platform,campaign=campaign,impressions=impressions,clicks=2,engagements=1,conversions=0))
        rows=[row('2026-12-01','discord','Launch',100),row('2026-12-04','discord','Launch',200),row('2026-12-04','bluesky','Other',400)]
        d=advanced_dashboard(rows,'','2026-12-04','2026-12-06','discord')
        self.assertEqual(d['coverage_percent'],33.3);self.assertEqual(d['overall']['change']['impressions'],100);self.assertIsNone(d['daily'][1]['measurement']['totals']);self.assertEqual(len(d['campaigns']),1)
    def test_auto_video_and_three_formats(self):
        with tempfile.TemporaryDirectory() as d:
            s,m=self.manager(d)
            try:
                data={'brand':'ugn','topic':'Launch','facts':'Original confirmed facts.','cta':'Join today','mode':'silent','preset':'launch','aspect':'wide','animation':'slide','transition':'dip','confirm':True}
                v=m.auto_produce(data);src=m.asset_path(v['asset']);self.assertGreater(probe(ffmpeg_path(),src)[0],8);self.assertFalse(probe(ffmpeg_path(),src)[1]);self.assertTrue((m.narrations/Path(v['srt']).name).is_file())
                before=sha(src);batch=m.resize_all({'asset':v['asset'],'confirm':True});self.assertEqual(set(batch['variants']),{'vertical','wide','square'});self.assertEqual(sha(src),before)
                for key,asset in batch['variants'].items():
                    info=subprocess.run([ffmpeg_path(),'-i',str(m.asset_path(asset))],capture_output=True).stderr.decode(errors='replace')
                    self.assertIn({'vertical':'720x1280','wide':'1280x720','square':'720x720'}[key],info)
                with zipfile.ZipFile(m.exports/('creative-'+Path(batch['url']).name)) as z:self.assertEqual(set(z.namelist()),{'vertical.mp4','wide.mp4','square.mp4','manifest.json'})
            finally:self.stop(s)
    def test_auto_voice_with_exact_cues(self):
        with tempfile.TemporaryDirectory() as d:
            s,m=self.manager(d)
            try:
                with patch('narration.synthesize',side_effect=silent_speech):
                    v=m.auto_produce({'brand':'ugn','topic':'Test','facts':'Confirmed facts','cta':'Join','mode':'voice','preset':'event','aspect':'square','animation':'fade','transition':'cut','confirm':True})
                self.assertTrue(probe(ffmpeg_path(),m.asset_path(v['asset']))[1]);self.assertAlmostEqual(v['duration'],1.5);self.assertTrue((m.narrations/Path(v['wav']).name).is_file())
            finally:self.stop(s)
    def test_whisper_package_extraction_and_consent(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);z=root/'test.zip'
            with zipfile.ZipFile(z,'w') as f:
                f.writestr('bin/whisper-cli.exe',b'test');f.writestr('bin/ggml.dll',b'dll');f.writestr('../bad.exe',b'no');f.writestr('bin/other.exe',b'no')
            exe=extract_whisper(z,root/'bin',sha(z));self.assertEqual(exe.read_bytes(),b'test');self.assertFalse((root/'bin'/'other.exe').exists())
            with self.assertRaises(ValueError):start('whisper',False,root)
            self.assertFalse(whisper_ready(root))
    def test_transcription_requires_install(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(ValueError,'Install the local Whisper'):transcribe(Path(d)/'x.mp4',d,d)
    @unittest.skipUnless(os.name=='nt' and whisper_ready(ROOT),'Actual local Whisper runtime not installed')
    def test_actual_whisper(self):
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d);wav=folder/'voice.wav';src=folder/'video.mp4';duration=synthesize({'text':'Welcome to our community. This is a local speech recognition test.','voice':'','rate':0},wav)
            subprocess.run([ffmpeg_path(),'-y','-f','lavfi','-i','color=s=320x240:r=24','-i',str(wav),'-t',str(duration),'-c:v','libx264','-c:a','aac',str(src)],check=True,capture_output=True)
            out,raw=transcribe(src,folder,ROOT);self.assertTrue(out.is_file());self.assertIn('community',raw.lower())
