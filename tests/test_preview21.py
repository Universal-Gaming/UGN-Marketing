import copy,datetime as dt,io,json,tempfile,time,unittest,zipfile
from pathlib import Path
from unittest.mock import patch
from strategy21 import StrategyStudio
from backup21 import create_backup,restore_backup
from control20 import ControlCenter
from automation19 import Automation
from command18 import CommandCenter
from marketing import Marketing
from social import SocialManager
from fixtures import BRANDS
import test_preview14

class Preview21Tests(unittest.TestCase):
    manager=test_preview14.Preview14Tests.manager
    stop=test_preview14.Preview14Tests.stop
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.s,self.m=self.manager(self.tmp.name);self.marketing=Marketing(self.s.data)
        self.c=CommandCenter(self.m,self.marketing,False);self.a=Automation(self.m,self.marketing,False);self.ctl=ControlCenter(self.m,self.marketing,self.a,False);self.st=StrategyStudio(self.m,self.marketing,self.c,self.a,self.ctl)
        self.brief={'brand':'ugn','topic':'Creator launch','goal':'Invite new members','facts':'Verified original community event','cta':'Join today','platforms':['discord'],'days':7,'zone':'UTC'}
    def tearDown(self):
        self.stop(self.s);self.tmp.cleanup()
    def record(self,ref,**kw):
        return dict({'platform':'discord','reference':ref,'campaign':'Launch','published':(dt.date.today()-dt.timedelta(days=2)).isoformat()+'T10:00','zone':'UTC','impressions':200,'clicks':10},**kw)
    def import_data(self,rows,brand='ugn'):
        req={'brand':brand,'format':'json','raw':json.dumps(rows)}
        p=self.st.import_preview(req);return self.st.import_apply(dict(req,ticket=p['ticket'],confirm=True))
    def test_import_preview_and_coverage(self):
        self.import_data([self.record('a',engagements=12,conversions=2),self.record('b')])
        self.import_data([self.record('a',impressions=300,engagements=20,conversions=3)])
        self.import_data([self.record('a',impressions=1000)],'fbnc')
        r=self.st.analytics({'brand':'ugn','days':30})
        self.assertEqual(r['total']['impressions'],500);self.assertEqual(r['total']['engagements']['recorded_sum'],20);self.assertEqual(r['total']['engagements']['coverage'],1);self.assertFalse(r['total']['conversions']['complete'])
    def test_import_stale_and_atomic_invalid(self):
        req={'brand':'ugn','format':'json','raw':json.dumps([self.record('one')])};preview=self.st.import_preview(req)
        self.import_data([self.record('one',clicks=15)])
        with self.assertRaises(ValueError):self.st.import_apply(dict(req,ticket=preview['ticket'],confirm=True))
        with self.assertRaises(ValueError):self.import_data([self.record('two'),self.record('bad',clicks=201)])
        self.assertEqual(len(self.m.production['posting_observations']),1)
        with self.assertRaises(ValueError):self.import_data([self.record('same'),self.record('same')])
    def test_csv_import(self):
        r=self.record('csv');keys=list(r)
        raw=','.join(keys)+',engagements,conversions\n'+','.join(str(r[k]) for k in keys)+',0,\n'
        req={'brand':'ugn','format':'csv','raw':raw};rev=self.st.import_preview(req);self.st.import_apply(dict(req,ticket=rev['ticket'],confirm=True))
        t=self.st.analytics({'brand':'ugn'})['total'];self.assertEqual(t['engagements']['recorded_sum'],0);self.assertIsNone(t['conversions']['recorded_sum'])
    def test_pipeline_creates_manual_drafts_and_reviews(self):
        p=self.st.save_pipeline(dict(self.brief,name='Pipeline',steps=['score','review','report']))
        with self.assertRaises(ValueError):self.st.run_pipeline({'id':p['id']})
        r=self.st.run_pipeline({'id':p['id'],'confirm':True});self.assertEqual(r['status'],'complete',r)
        self.assertEqual([s['step'] for s in r['steps']],['strategy','drafts','score','review','report']);self.assertEqual(len(self.m.posts),7)
        self.assertTrue(all(t['status']=='draft' and t['mode']=='manual' for p in self.m.posts for t in p['targets']))
        self.assertEqual(len(self.ctl.state['reviews']),7);self.assertIsNotNone(r['steps'][2]['result']['average'])
        self.st.state['runs'][0]['status']='running';self.m.save()
        st=StrategyStudio(self.m,self.marketing,self.c,self.a,self.ctl);self.assertEqual(st.state['runs'][0]['status'],'interrupted')
    def test_strategy_and_scoring(self):
        r=self.st.strategy(self.brief);self.assertEqual(len(r['plan']['plan']),7)
        post=self.m.save_draft({'brand':'ugn','title':'Original guide','caption':'Short','prompt':'','due':time.time()+3600,'targets':[{'platform':'youtube','mode':'manual','status':'draft'}]})
        score=self.st.score({'brand':'ugn','ids':[post['id']],'cta':'Join today'})['scores'][0]
        self.assertLess(score['score'],75);self.assertTrue(any(c['check']=='Media readiness' and not c['passed'] for c in score['checks']))
        self.assertIsNone(score['observed']['impressions'])
    def test_health_snapshot(self):
        result=self.st.health();self.assertIn('Disk free',[c['name'] for c in result['checks']]);self.assertEqual(result['publishing'],{})
    def test_backup_restore_media_and_disable_automation(self):
        root=Path(self.tmp.name)/'source';root.mkdir();data=root/'data';data.mkdir()
        brand='a'*32;post='b'*32;asset='c'*32
        (data/'profiles.json').write_text(json.dumps({brand:BRANDS['ugn']}))
        (data/'social-assets').mkdir();(data/'social-assets'/(asset+'.mp4')).write_bytes(b'original media')
        (data/'private').mkdir();(data/'private'/'secret.json').write_text('TOP SECRET')
        (data/'social.json').write_text(json.dumps({'posts':[{'id':post,'brand':brand,'title':'Original','caption':'Caption','prompt':'','due':time.time()+3600,'targets':[{'platform':'discord','mode':'auto','status':'scheduled','account':'SECRET'}],'asset':'u:'+asset}], 'assets':[{'id':asset}],'production':{'production_queue':[{'status':'queued'}],'automation19':{'workflows':[{'frequency':'weekly'}]},'control20':{'agents':[{'frequency':'daily'}]}}}))
        (data/'marketing.json').write_text(json.dumps({'watches':[{'enabled':True}]}))
        (data/'jobs.json').write_text(json.dumps([{'id':'d'*32,'status':'queued'}]))
        archive=Path(self.tmp.name)/'backup.zip';create_backup(root,archive,True)
        with zipfile.ZipFile(archive) as z:
            self.assertNotIn('private/secret.json',z.namelist());self.assertNotIn(b'SECRET',z.read('social.json'))
        dest=Path(self.tmp.name)/'fresh';dest.mkdir();restore_backup(dest,archive)
        restored=json.loads((dest/'data'/'social.json').read_text())
        self.assertEqual(restored['posts'][0]['targets'][0]['status'],'needs_review');self.assertEqual(restored['posts'][0]['targets'][0]['mode'],'manual')
        self.assertEqual(restored['production']['control20']['agents'][0]['frequency'],'manual');self.assertEqual(restored['production']['production_queue'][0]['status'],'interrupted')
        self.assertEqual((dest/'data'/'social-assets'/(asset+'.mp4')).read_bytes(),b'original media')
        self.assertFalse((dest/'data'/'private').exists());self.assertFalse(json.loads((dest/'data'/'marketing.json').read_text())['watches'][0]['enabled'])
        with self.assertRaises(ValueError):restore_backup(dest,archive)
    def test_backup_rejects_tampering_and_traversal(self):
        root=Path(self.tmp.name)/'fresh';root.mkdir();archive=Path(self.tmp.name)/'evil.zip'
        with zipfile.ZipFile(archive,'w') as z:
            z.writestr('manifest.json',json.dumps({'format':'ugn-installation-backup','version':1,'media':True,'entries':[{'path':'../evil.txt','size':1,'sha256':'a'*64}]}));z.writestr('../evil.txt','x')
        with self.assertRaises(ValueError):restore_backup(root,archive)
        self.assertFalse((root/'evil.txt').exists());self.assertEqual([p.name for p in (root/'data').iterdir()],['instance.lock'])
