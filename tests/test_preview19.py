import base64,datetime as dt,io,json,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from automation19 import Automation,performance,period_bounds
from command18 import CommandCenter
from fixtures import BRANDS
from marketing import Marketing
from social import SocialManager,validate
import test_preview14,test_preview16

class Preview19Tests(unittest.TestCase):
    manager=test_preview14.Preview14Tests.manager
    stop=test_preview14.Preview14Tests.stop
    fixture=test_preview16.Preview16Tests.fixture
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.s,self.m=self.manager(self.tmp.name);self.marketing=Marketing(self.s.data)
        self.c=CommandCenter(self.m,self.marketing,False);self.a=Automation(self.m,self.marketing,False)
    def tearDown(self):
        self.a.stop.set();self.stop(self.s);self.tmp.cleanup()
    def record(self,ref,day,**kw):
        return self.c.add_observation(dict({'brand':'ugn','platform':'discord','reference':ref,'published':day.isoformat()+'T10:00','zone':'UTC','impressions':200,'clicks':20,'campaign':'Launch'},**kw))
    def test_closed_reports_periods_and_no_double_counts(self):
        anchor=dt.date(2026,6,8)
        a,b=period_bounds('weekly',anchor);self.assertEqual((a.isoformat(),b.isoformat()),('2026-06-01','2026-06-07'))
        self.record('one',a);self.record('two',b);self.record('foreign',b,brand='fbnc',clicks=100);self.record('previous',a-dt.timedelta(days=1),clicks=5)
        r=self.a.report({'brand':'ugn','period':'weekly'},day=anchor);self.assertEqual(r['current']['impressions'],400);self.assertEqual(r['platforms'][0]['ctr_change_pp'],7.5)
        self.record('one',a,clicks=50)
        stable=self.a.report({'brand':'ugn','period':'weekly'},False,anchor);self.assertEqual(stable['current']['clicks'],40)
        r2=self.a.report({'brand':'ugn','period':'weekly'},True,anchor);self.assertEqual(r['id'],r2['id']);self.assertEqual(r2['current']['clicks'],70)
        empty=self.a.report({'brand':'craft','period':'monthly'},day=anchor);self.assertIsNone(empty['current']['impressions'])
    def test_segment_filters_and_scope(self):
        self.record('one',dt.date.today()-dt.timedelta(days=2));self.record('two',dt.date.today()-dt.timedelta(days=1),campaign='Other');self.record('three',dt.date.today()-dt.timedelta(days=1),brand='fbnc')
        r=self.a.segment_save({'brand':'ugn','name':'New players','need':'Original tutorials','platform':'discord','campaign':'Launch'})
        out=self.a.segment_view({'brand':'ugn','days':30});self.assertEqual(out['segments'][0]['metrics']['impressions'],200)
        r2=self.a.segment_save({'brand':'ugn','name':'new players','need':'Guides','platform':'discord','campaign':''});self.assertEqual(r['id'],r2['id'])
        self.assertEqual(self.a.segment_view({'brand':'ugn'})['segments'][0]['metrics']['observations'],2)
        self.assertEqual(self.a.segment_view({'brand':'fbnc'})['segments'],[])
    def test_brand_checks(self):
        self.marketing.state['brand_kits']['ugn']={'cta':'Join today','colors':['#111111','#222222','#333333','#FFFFFF']}
        r=self.a.check({'brand':'ugn','caption':'Example Network Join today #Gaming https://bad.example','required':'Join','avoid':'guaranteed','colors':['#111111','#77AA22']})
        checks={x['check']:x['status'] for x in r['checks']}
        self.assertEqual(checks['Brand name'],'pass');self.assertEqual(checks['Links'],'review');self.assertEqual(checks['Declared palette'],'review')
    def test_recycle_verified_link_and_review_guard(self):
        p=dict(validate({'brand':'ugn','title':'Original','caption':'Original facts','prompt':'','due':time.time()-20*86400,'targets':[{'platform':'discord','mode':'manual'}]},self.m.brands),id='f'*32,created=time.time()-20*86400,updated=time.time())
        p['targets'][0]['status']='published_manual';self.m.posts.append(p);self.m.save()
        self.record(p['id'],dt.date.today()-dt.timedelta(days=20));self.record('unlinked',dt.date.today()-dt.timedelta(days=20))
        candidates=self.a.recycle({'brand':'ugn'})['candidates'];self.assertEqual(len(candidates),1)
        data=dict(candidates[0],brand='ugn',caption='Updated original facts',confirm=True)
        with self.assertRaises(ValueError):self.a.recycle_create(dict(data,confirm=False))
        with self.assertRaises(ValueError):self.a.recycle_create(dict(data,caption=p['caption']))
        new=self.a.recycle_create(data);self.assertEqual(new['targets'][0]['status'],'draft');self.assertEqual(new['targets'][0]['mode'],'manual')
        self.assertEqual(len(self.a.recycle({'brand':'ugn'})['candidates']),0)
        with self.assertRaises(ValueError):self.a.recycle_create(data)
    def test_real_images_ads_and_scope(self):
        buf=io.BytesIO();Image.new('RGB',(160,100),'purple').save(buf,'PNG')
        a=self.a.asset_add({'brand':'ugn','name':'Backdrop','tags':'launch','kind':'image','image':base64.b64encode(buf.getvalue()).decode()})
        self.assertTrue(self.a.asset_path(a['id']).is_file())
        with self.assertRaises(ValueError):self.a.asset_add({'brand':'ugn','name':'Malformed','kind':'image','image':'bad'})
        data={'brand':'ugn','topic':'Creator launch','facts':'Verified community event','cta':'Join today','platform':'discord','aspect':'wide','background':a['id'],'confirm':True}
        with self.assertRaises(ValueError):self.a.ad(dict(data,brand='fbnc'))
        result=self.a.ad(data);self.assertEqual(len(result['assets']),3)
        for v in result['assets']:
            with Image.open(self.a.asset_path(v['id'])) as im:self.assertEqual(im.size,(1200,628));self.assertGreater(len(im.getcolors(2000000)),10)
            self.assertIn('Verified community event',v['caption'])
        self.assertEqual(len(self.m.posts),0)
        self.a.remove({'kind':'assets','id':a['id']});self.assertFalse((self.a.folder/(a['id']+'.png')).exists())
    def test_video_library_preserves_original(self):
        src=self.fixture(self.tmp.name)
        with src.open('rb') as f:key=self.m.import_video('source.mp4',f,src.stat().st_size)
        a=self.a.asset_add({'brand':'ugn','name':'Video','kind':'video','source':key})
        p=self.a.asset_path(a['id']);self.a.remove({'kind':'assets','id':a['id']});self.assertTrue(p.is_file())
    def test_workflow_recommend_and_recurring_dedupe(self):
        with patch('automation19.generate',return_value={'steps':['report','ad'],'reason':'Review and create'}) as gen:
            r=self.a.recommend({'brand':'ugn','goal':'Prepare creative','model':'qwen2.5:3b','local_only_confirm':True});self.assertEqual(r['steps'],['report','ad']);gen.assert_called_once()
        with self.assertRaises(ValueError):self.a.save_workflow({'brand':'ugn','name':'Unsafe','steps':['ad'],'frequency':'weekly','confirm':True})
        w=self.a.save_workflow({'brand':'ugn','name':'Review','steps':['report','segments','brand-check'],'frequency':'weekly','caption':'Example Network','confirm':True})
        self.a.tick(dt.date(2026,6,8));self.a.tick(dt.date(2026,6,8));s=self.a.snapshot()
        self.assertEqual(len(s['runs']),1);self.assertEqual(s['runs'][0]['status'],'complete');self.assertEqual([x['step'] for x in s['runs'][0]['steps']],w['steps'])
        self.assertEqual(len(s['reports']),8)
        self.a.tick(dt.date(2026,6,15));self.assertEqual(len(self.a.snapshot()['runs']),2)
        a=Automation(SocialManager(self.s,False),self.marketing,False);a.tick(dt.date(2026,6,15));self.assertEqual(len(a.snapshot()['runs']),2)
    def test_manual_workflow_and_interrupted(self):
        w=self.a.save_workflow({'brand':'ugn','name':'Ad workflow','steps':['report','ad'],'frequency':'manual','topic':'Launch','facts':'Original verified project','cta':'Join','aspect':'square','platform':'discord'})
        with self.assertRaises(ValueError):self.a.run_workflow({'id':w['id']})
        r=self.a.run_workflow({'id':w['id'],'confirm':True});self.assertEqual(r['status'],'complete');self.assertEqual(len(r['steps'][1]['result']['assets']),3)
        self.a.state['runs'][0]['status']='running';self.m.save()
        a=Automation(SocialManager(self.s,False),self.marketing,False);self.assertEqual(a.snapshot()['runs'][0]['status'],'interrupted')
