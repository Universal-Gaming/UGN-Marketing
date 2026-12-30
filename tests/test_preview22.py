import datetime as dt,json,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
from growth22 import GrowthStudio,forecast
from model_manager22 import ModelManager,groups
import test_preview21
from timeline import probe
from dependencies import ffmpeg_path

class Preview22Tests(unittest.TestCase):
    setUp=test_preview21.Preview21Tests.setUp
    tearDown=test_preview21.Preview21Tests.tearDown
    manager=test_preview21.Preview21Tests.manager
    stop=test_preview21.Preview21Tests.stop
    record=test_preview21.Preview21Tests.record
    import_data=test_preview21.Preview21Tests.import_data
    def studio(self):
        return GrowthStudio(self.m,self.marketing,self.c,self.a,self.ctl,self.st)
    def measured(self):
        return [self.record(str(i),published=(dt.date.today()-dt.timedelta(days=2+i//2)).isoformat()+'T10:00',impressions=100+i*10,clicks=5+i,engagements=10+i) for i in range(8)]
    def test_audience_scoping_and_ai_contract(self):
        self.import_data(self.measured());self.import_data([self.record('other',impressions=10000)],'fbnc')
        self.a.segment_save({'brand':'ugn','name':'Creator audience','need':'Learn to create','platform':'discord','campaign':'Launch'})
        g=self.studio();r=g.audience({'brand':'ugn'})
        self.assertEqual(r['total']['observations'],8);self.assertEqual(r['segments'][0]['metrics']['observations'],8)
        with patch('growth22.generate',return_value={'ideas':['Test a guide','Measure actual clicks']}):
            r=g.audience({'brand':'ugn','model':'qwen2.5:3b','local_only_confirm':True});self.assertEqual(r['mode'],'local AI')
        with self.assertRaises(ValueError):g.audience({'brand':'ugn','model':'qwen2.5:3b'})
    def test_forecast_threshold_and_optional_coverage(self):
        g=self.studio();self.assertIsNone(g.forecast({'brand':'ugn','count':10})['scenarios'])
        self.import_data(self.measured());r=g.forecast({'brand':'ugn','count':10,'platform':'discord'})
        self.assertEqual(r['scenarios']['impressions']['baseline'],1350)
        self.assertIsNone(r['scenarios']['conversions']);self.assertEqual(r['scenarios']['engagements']['baseline'],135)
        self.assertIsNone(g.forecast({'brand':'ugn','campaign':'nonexistent'})['scenarios'])
    def test_schedule_preview_and_stale_guard(self):
        g=self.studio();self.import_data(self.measured())
        for i in range(3):self.m.save_draft({'brand':'ugn','title':f'Draft {i}','caption':'Original','due':time.time()+3600+i*86400,'targets':[{'platform':'discord'}]})
        req={'brand':'ugn','platform':'discord','zone':'UTC','days':30,'count':3,'start':(dt.date.today()+dt.timedelta(days=1)).isoformat()}
        r=g.schedule_preview(req);self.assertEqual(len(r['items']),3);self.assertEqual(len({x['local'][:10] for x in r['items']}),3)
        self.m.posts[0]['caption']='Edited'
        with self.assertRaises(ValueError):g.schedule_apply(dict(req,confirm=True,ticket=r['ticket']))
        r=g.schedule_preview(req);g.schedule_apply(dict(req,confirm=True,ticket=r['ticket']))
        self.assertEqual([p['due'] for p in self.m.posts],[x['due'] for x in r['items']])
        self.assertTrue(all(p['targets'][0]['status']=='draft' for p in self.m.posts))
    def test_unmeasured_schedule_exploration_and_multi_destination_excluded(self):
        g=self.studio();self.m.save_draft({'brand':'ugn','title':'Single','caption':'Original','due':time.time()+3600,'targets':[{'platform':'discord'}]})
        self.m.save_draft({'brand':'ugn','title':'Multiple','caption':'Original','due':time.time()+3600,'targets':[{'platform':'discord'},{'platform':'youtube'}]})
        r=g.schedule_preview({'brand':'ugn','platform':'discord','zone':'UTC','start':(dt.date.today()+dt.timedelta(days=1)).isoformat()})
        self.assertEqual(len(r['items']),1);self.assertEqual(r['items'][0]['source'],'exploration')
    def test_reviewed_variations_tamper_repeat_and_destination(self):
        g=self.studio();req={'brand':'ugn','platform':'discord','topic':'Creator event','facts':'Original community project','cta':'Join today','count':3}
        r=g.variations(req);self.assertEqual(len({v['caption'] for v in r['items']}),3)
        pack={k:r[k] for k in ('brand','platform','items','mode')};apply={'pack':pack,'ticket':r['ticket'],'confirm':True}
        pack['items'][0]['caption']+='tampered'
        with self.assertRaises(ValueError):g.variants_apply(apply)
        r=g.variations(req);apply.update(pack={k:r[k] for k in ('brand','platform','items','mode')},ticket=r['ticket'])
        self.assertEqual(g.variants_apply(apply)['count'],3)
        with self.assertRaises(ValueError):g.variants_apply(apply)
        self.assertTrue(all(p['targets'][0]['mode']=='manual' for p in self.m.posts))
        with self.assertRaises(ValueError):g.variations(dict(req,platform='x',facts='X'*400))
    def test_real_advanced_template(self):
        g=self.studio();req={'brand':'ugn','name':'Creative event','layout':'event','aspect':'square','transition':'fade','seconds':2,'title':'Creator event','detail':'An original community activity','cta':'Join today'}
        t=g.template_save(req)
        with self.assertRaises(ValueError):g.template_render({'brand':'fbnc','id':t['id'],'confirm':True})
        r=g.template_render({'brand':'ugn','id':t['id'],'confirm':True});self.assertEqual(r['duration'],6)
        path=self.m.asset_path(r['asset']);self.assertIsNotNone(path);duration,audio=probe(ffmpeg_path(),path);self.assertAlmostEqual(duration,6,places=1);self.assertFalse(audio)
        self.assertEqual(g.dashboard({'brand':'ugn'})['renders'][0]['asset'],r['asset'])
        self.assertFalse(g.dashboard({'brand':'fbnc'})['renders'])
    def test_automation_dashboard_scoped(self):
        g=self.studio()
        self.st.save_pipeline(dict(self.brief,name='Local pipeline',steps=['score']))
        self.m.production['production_queue'].append({'id':'queue','status':'queued','request':{'brand':'ugn'}})
        r=g.dashboard({'brand':'ugn'});self.assertEqual(r['groups']['pipelines']['definitions'][0]['name'],'Local pipeline');self.assertEqual(r['queue'][0]['id'],'queue')
        self.assertFalse(g.dashboard({'brand':'fbnc'})['queue'])
    def test_model_inventory_verification_non_destructive(self):
        m=ModelManager(self.s.root);p,digest=groups(self.s.root)['image'][0];p.parent.mkdir(parents=True);p.write_bytes(b'weights')
        r=m.inventory();self.assertTrue(next(g for g in r['groups'] if g['id']=='image')['complete'])
        with self.assertRaises(ValueError):m.verify({'model':'image'})
        m.verify({'model':'image','confirm':True})
        for _ in range(100):
            if m.inventory()['verification']['status']!='checking':break
            time.sleep(.01)
        self.assertEqual(m.inventory()['verification']['files'][0]['status'],'checksum mismatch');self.assertEqual(p.read_bytes(),b'weights')
        with patch('model_manager22.ollama_inventory',return_value={'reachable':True,'models':[]}):
            self.assertTrue(m.inventory({'scan_local':True})['ollama']['reachable'])
