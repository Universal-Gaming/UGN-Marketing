import base64,io,json,tempfile,time,unittest,zipfile
from pathlib import Path
from unittest.mock import patch
from fixtures import BRANDS
import test_preview14
import test_preview16
from video17 import W,H,frame_features,understand,render_variants
from campaign17 import optimize,values
from marketing import metric_row
from dependencies import ffmpeg_path
from timeline import probe
from model_setup import sha
import writing

class Preview17Tests(unittest.TestCase):
    manager=test_preview14.Preview14Tests.manager
    stop=test_preview14.Preview14Tests.stop
    fixture=test_preview16.Preview16Tests.fixture
    def test_focus_estimate_and_flat_fallback(self):
        raw=bytearray([32]*(W*H))
        for y in range(15,75):
            for x in range(115,145):raw[y*W+x]=220 if x%2 else 20
        self.assertGreater(frame_features(raw)['focus'][0],.7)
        self.assertEqual(frame_features(bytes([80])*(W*H))['focus'],[.5,.5])
    def test_vision_samples_and_consent(self):
        with tempfile.TemporaryDirectory() as d:
            src=self.fixture(d)
            with patch('video17.generate',return_value={'summary':'Two colored scenes','frames':[{'description':'Colored frame'}]*3}) as gen:
                with self.assertRaises(ValueError):understand(src,5,'qwen2.5vl:3b',False)
                result=understand(src,5,'qwen2.5vl:3b',True)
                self.assertEqual(len(result['observations']),3)
                self.assertTrue(all(base64.b64decode(v).startswith(b'\xff\xd8') for v in gen.call_args.kwargs['images']))
                self.assertNotIn('images',result)
    def test_local_vision_request_contract(self):
        class Response:
            def __init__(self,body):self.body=body
            def __enter__(self):return self
            def __exit__(self,*a):pass
            def read(self,*a):return self.body
        class Opener:
            def __init__(self):self.requests=[]
            def open(self,req,timeout):
                self.requests.append(req)
                if req.full_url.endswith('/api/tags'):return Response(json.dumps({'models':[{'name':'qwen2.5vl:3b','size':3000000000}]}).encode())
                return Response(json.dumps({'response':'{"summary":"test"}','done_reason':'stop'}).encode())
        op=Opener();img=base64.b64encode(b'\xff\xd8test').decode()
        with patch('writing.urllib.request.build_opener',return_value=op):
            self.assertEqual(writing.generate('qwen2.5vl:3b','Describe visual',images=[img])['summary'],'test')
            self.assertEqual(json.loads(op.requests[1].data)['images'],[img]);self.assertEqual(op.requests[1].full_url,'http://127.0.0.1:11434/api/generate')
            with self.assertRaises(ValueError):writing.generate('cloud:latest','test',images=[img])
    def test_real_repurpose_and_draft_batch(self):
        with tempfile.TemporaryDirectory() as d:
            s,m=self.manager(d)
            try:
                src=self.fixture(d);digest=sha(src)
                with src.open('rb') as f:asset=m.import_video('source.mp4',f,src.stat().st_size)
                data={'brand':'ugn','topic':'Launch','facts':'Verified community feature','cta':'Join','goal':'Invite members','platforms':['instagram','discord'],'days':3,'reframe':'smart','length':5,'asset':asset,'confirm':True}
                r=m.campaign_package(data,{'colors':['#111111','#9667FF','#37DAEA','#FFFFFF']},True)
                self.assertEqual(r['draft_count'],6);self.assertEqual(len(m.posts),6);self.assertEqual(sha(src),digest)
                self.assertEqual(set(r['variants']),{'vertical','square','wide'})
                for p in m.posts:
                    self.assertEqual(p['asset'],r['variants'][r['platforms'][p['targets'][0]['platform']]['format']])
                    self.assertEqual(p['targets'][0]['status'],'draft');self.assertEqual(p['targets'][0]['mode'],'manual')
                for k,a in r['variants'].items():
                    self.assertTrue(probe(ffmpeg_path(),m.asset_path(a))[1])
                    self.assertTrue((m.exports/('thumbnail-'+a[2:]+'.png')).is_file())
                with zipfile.ZipFile(m.exports/('creative-'+Path(r['url']).name)) as z:
                    self.assertIsNone(z.testzip());self.assertIn('captions/instagram.txt',z.namelist());self.assertIn('wide.png',z.namelist())
                self.assertEqual(m.production_snapshot()['campaign_packages'][0]['draft_count'],6)
            finally:self.stop(s)
    def test_no_source_offline_production_and_rollback(self):
        with tempfile.TemporaryDirectory() as d:
            s,m=self.manager(d)
            try:
                data={'brand':'ugn','topic':'Launch','facts':'Verified feature','cta':'Join','platforms':['discord'],'days':3,'reframe':'smart','length':5,'confirm':True}
                with patch('video17.render_variants',side_effect=ValueError('render failed')):
                    with self.assertRaises(ValueError):m.campaign_package(data,{},True)
                self.assertEqual(m.posts,[]);self.assertEqual(m.assets,[])
                self.assertEqual(list(m.exports.glob('creative-*')),[])
                r=m.campaign_package(data,{},False);self.assertEqual(r['reframe'],'fit');self.assertEqual(r['draft_count'],0);self.assertEqual(m.posts,[]);self.assertGreater(r['analysis']['selected']['end'],5)
            finally:self.stop(s)
    def test_optimization_only_measured_platforms(self):
        def row(day,p,imp,click):return metric_row(dict(date=day,platform=p,campaign='Launch',impressions=imp,clicks=click,engagements=0,conversions=0))
        rows=[row('2026-12-01','discord',200,10),row('2026-12-06','discord',200,8),row('2026-12-06','instagram',50,10)]
        data={'campaign':'Launch','start':'2026-12-05','end':'2026-12-08','goal':'Improve CTR'}
        d=optimize(rows,data);self.assertEqual(d['coverage_days'],1);self.assertEqual(d['experiments'][0]['platform'],'discord')
        with patch('campaign17.generate',return_value={'experiments':[{'platform':'discord','experiment':'Test a hook','metric':'CTR'}]}) as g:
            d=optimize(rows,dict(data,model='qwen2.5:3b',local_only_confirm=True));self.assertIn('200',g.call_args.args[1]);self.assertEqual(d['mode'],'local AI with measured evidence')
        with patch('campaign17.generate') as g:
            d=optimize([],dict(data,model='qwen2.5:3b',local_only_confirm=True));g.assert_not_called();self.assertEqual(d['experiments'][0]['platform'],'all')
        self.assertRaises(ValueError,values,{'topic':'Topic','facts':'Facts','cta':'Join','platforms':['discord','instagram'],'days':90},True)
