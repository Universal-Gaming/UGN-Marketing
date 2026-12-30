import tempfile,time,unittest,subprocess,zipfile,base64
from pathlib import Path
from unittest.mock import patch
from fixtures import BRANDS
import test_preview14
from campaigns import ANGLES
from production import strategy
from creative16 import compose,brand_copy
from clip_intelligence import parse_srt,analyze,animate_subtitles
from storyboards import Storyboards
from dependencies import ffmpeg_path
from timeline import probe
from model_setup import sha
from PIL import Image

class Preview16Tests(unittest.TestCase):
    manager=test_preview14.Preview14Tests.manager
    stop=test_preview14.Preview14Tests.stop
    def test_quarterly_campaign(self):
        with tempfile.TemporaryDirectory() as d:
            s,m=self.manager(d)
            try:
                plan=strategy(BRANDS['ugn'],'ugn','Invite members','Verified features','Join','Launch','',[],['discord','instagram'],days=90)
                self.assertEqual(len(plan['plan']),90);self.assertEqual(len(set(ANGLES)),90)
                saved=m.save_production('strategies',plan)
                rows=m.strategy_create({'id':saved['id'],'confirm':True})
                self.assertEqual(len(rows),90);self.assertEqual(len({p['title'] for p in rows}),90)
                self.assertEqual(rows[-1]['due']-rows[0]['due'],89*86400)
                self.assertTrue(all(t['status']=='draft' and t['mode']=='manual' for p in rows for t in p['targets']))
                ticket,review,_=m.bulk_review(rows[0]['group_id']);self.assertEqual(len(review),90)
                with self.assertRaises(ValueError):m.bulk_schedule(rows[0]['group_id'],ticket,False)
                self.assertTrue(all(t['status']=='draft' for p in m.posts for t in p['targets']))
            finally:self.stop(s)
    def test_voice_persistence_and_brand_copy(self):
        with tempfile.TemporaryDirectory() as d:
            s,m=self.manager(d)
            try:
                m.save_brand_voice({'brand':'ugn','tone':'professional','audience':'Creators','guidelines':'Clear and direct'})
                voice=m.production_snapshot()['brand_voices']['ugn'];self.assertEqual(voice['audience'],'Creators')
                data={'brand':'ugn','topic':'Launch','facts':'Original feature','cta':'Join','platform':'discord'}
                r=m.creative_brief(data,{'name':'UGN','theme':'cosmic'},'brand-copy')
                self.assertEqual(r['tone'],'professional');self.assertEqual(len(r['variants']),3);self.assertIn(BRANDS['ugn']['site'],r['variants'][0]['caption'])
                with patch('creative16.generate',return_value={'variants':[{'title':'Title','caption':'Original feature'}]*3}) as g:
                    r=m.creative_brief(dict(data,model='qwen2.5:3b',local_only_confirm=True),{'tagline':'Original brand'},'brand-copy')
                    self.assertIn('Creators',g.call_args.args[1]);self.assertIn('Original brand',g.call_args.args[1]);self.assertEqual(r['mode'],'local AI')
                with self.assertRaises(ValueError):m.creative_brief(dict(data,model='qwen2.5:3b'),{},'brand-copy')
                self.assertEqual(m.posts,[])
            finally:self.stop(s)
    def test_composition_and_sequential_reference_pipeline(self):
        with tempfile.TemporaryDirectory() as d:
            s,m=self.manager(d);b=Storyboards(m,False)
            try:
                p=compose(BRANDS['ugn'],{'colors':['#111111','#222222','#333333','#444444']},{'tone':'energetic'},{'topic':'Launch','facts':'Confirmed feature','cta':'Join','aspect':'vertical'})
                self.assertIn('#111111',p['scenes'][0]['image_prompt']);self.assertIn('Portrait framing',p['scenes'][0]['image_prompt'])
                s.stop=True;s.wake.set();s.worker.join(2);s.enabled=True
                data=dict(mode='image',title=p['title'],aspect='vertical',frames=33,checkpoint='test.safetensors',scenes=p['scenes'][:2],confirm=True)
                with patch('images.checkpoints',return_value=['test.safetensors']),patch('models.model_ready',return_value=True):created=b.create(data)
                def queue(payload,kind):
                    j={'id':f'{len(s.jobs)+1:032x}','status':'queued','kind':kind,'stage':'Queued'};s.jobs.append(j);return j
                def finish_image():
                    j=s.jobs[-1];Image.new('RGB',(64,64),'blue').save(s.output/(j['id']+'.png'));j['status']='complete'
                with patch.object(s,'submit_image',side_effect=lambda p:queue(p,'image')) as im,patch.object(s,'submit',side_effect=lambda p:queue(p,'video')) as vd,patch.object(m,'montage',return_value='u:'+'a'*32) as montage:
                    b.tick();b.tick();self.assertEqual(im.call_count,1);self.assertEqual(vd.call_count,0)
                    finish_image();b.tick();self.assertEqual(vd.call_args.args[0]['model'],'vace')
                    self.assertTrue(base64.b64decode(vd.call_args.args[0]['reference'].split(',')[1]).startswith(b'\x89PNG'))
                    s.jobs[-1]['status']='complete';b.tick();finish_image();b.tick();s.jobs[-1]['status']='complete';b.tick()
                    self.assertEqual(im.call_count,2);self.assertEqual(vd.call_count,2);montage.assert_called_once()
                self.assertEqual(b.snapshot()[0]['status'],'complete');self.assertEqual(m.posts,[])
            finally:self.stop(s)
    def fixture(self,root):
        src=Path(root)/'input.mp4'
        subprocess.run([ffmpeg_path(),'-y','-f','lavfi','-i','color=c=red:s=320x240:r=24:d=6','-f','lavfi','-i','color=c=blue:s=320x240:r=24:d=6','-f','lavfi','-i','sine=frequency=500:duration=12','-filter_complex','[0:v][1:v]concat=n=2:v=1:a=0[v]','-map','[v]','-map','2:a','-t','12','-c:v','libx264','-threads','2','-c:a','aac',str(src)],check=True,capture_output=True)
        return src
    def test_real_highlights_and_archive(self):
        with tempfile.TemporaryDirectory() as d:
            s,m=self.manager(d)
            try:
                src=self.fixture(d);before=sha(src)
                with src.open('rb') as f:asset=m.import_video('source.mp4',f,src.stat().st_size)
                r=m.highlights({'asset':asset,'count':2,'length':5,'confirm':True})
                self.assertEqual(len(r['highlights']),2);self.assertTrue(any(c['scene_changes']>=1 for c in r['highlights']));self.assertEqual(sha(src),before)
                for c in r['highlights']:self.assertTrue(probe(ffmpeg_path(),m.asset_path(c['asset']))[1])
                with zipfile.ZipFile(m.exports/('creative-'+Path(r['url']).name)) as z:self.assertIn('manifest.json',z.namelist())
            finally:self.stop(s)
    def test_real_all_subtitle_styles(self):
        with tempfile.TemporaryDirectory() as d:
            src=self.fixture(d);before=sha(src)
            raw='1\n00:00:00,000 --> 00:00:02,000\nWelcome to the community!\n\n2\n00:00:06,000 --> 00:00:09,000\nJoin today!'
            cues=parse_srt(raw)
            for style in ('fade','slide','pop','karaoke'):
                out=Path(d)/(style+'.mp4');animate_subtitles(src,cues,style,'#37DAEA',d,out);self.assertTrue(probe(ffmpeg_path(),out)[1]);self.assertGreater(out.stat().st_size,0)
            self.assertEqual(sha(src),before)
    def test_srt_rejects_markup_overlap_bad_times(self):
        for txt in ('1\n00:00:00,000 --> 00:00:01,000\n{bad}','1\n00:99:00,000 --> 00:99:01,000\nBad','1\n00:00:00,000 --> 00:00:03,000\nOne\n\n2\n00:00:02,000 --> 00:00:04,000\nTwo'):
            with self.assertRaises(ValueError):parse_srt(txt)
