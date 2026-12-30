import copy,datetime as dt,json,tempfile,time,unittest
from unittest.mock import patch
from control20 import ControlCenter
from automation19 import Automation
from command18 import CommandCenter
from marketing import Marketing
from social import SocialManager
from fixtures import BRANDS
import test_preview14

class Preview20Tests(unittest.TestCase):
    manager=test_preview14.Preview14Tests.manager
    stop=test_preview14.Preview14Tests.stop
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.s,self.m=self.manager(self.tmp.name);self.marketing=Marketing(self.s.data)
        self.c=CommandCenter(self.m,self.marketing,False);self.a=Automation(self.m,self.marketing,False);self.ctl=ControlCenter(self.m,self.marketing,self.a,False)
    def tearDown(self):
        self.ctl.stop.set();self.a.stop.set();self.c.stop.set();self.stop(self.s);self.tmp.cleanup()
    def obs(self,ref,**kw):
        return self.c.add_observation(dict({'brand':'ugn','platform':'discord','reference':ref,'campaign':'Launch','published':(dt.date.today()-dt.timedelta(days=2)).isoformat()+'T10:00','zone':'UTC','impressions':200,'clicks':4},**kw))
    def draft(self,**kw):
        return self.m.save_draft(dict({'brand':'ugn','title':'Original launch','caption':'Original community event','prompt':'','due':time.time()+86400,'targets':[{'platform':'discord','mode':'manual'}]},**kw))
    def agent(self,**kw):
        return self.ctl.save_agent(dict({'brand':'ugn','name':'Optimize','kind':'optimizer','frequency':'daily','rule':'low-ctr','threshold':5,'days':30,'confirm':True},**kw))
    def test_optimization_evidence_scope(self):
        self.obs('one');self.obs('two');self.obs('other',brand='fbnc',clicks=150);self.obs('different',campaign='Other',clicks=100)
        r=self.ctl.optimize({'brand':'ugn','campaign':'Launch','days':30})
        self.assertEqual(r['total']['impressions'],400);self.assertEqual(r['total']['ctr'],2);self.assertTrue(r['platforms'][0]['qualified'])
        self.assertIsNone(self.ctl.optimize({'brand':'craft','days':30})['total']['impressions'])
    def test_daily_agent_condition_and_restart(self):
        a=self.agent();self.ctl.tick();self.ctl.tick();self.assertEqual(len(self.ctl.state['runs']),1);self.assertEqual(self.ctl.state['runs'][0]['status'],'skipped')
        self.obs('one');self.obs('two');next_day=dt.date.today()+dt.timedelta(days=1)
        self.ctl.tick(next_day);self.ctl.tick(next_day);self.assertEqual(len(self.ctl.state['runs']),2);self.assertEqual(self.ctl.state['runs'][0]['status'],'complete')
        m=SocialManager(self.s,False);auto=Automation(m,self.marketing,False);ctl=ControlCenter(m,self.marketing,auto,False)
        ctl.tick(next_day);self.assertEqual(len(ctl.state['runs']),2)
        self.assertEqual(len(self.m.posts),0)
    def test_agent_manual_ai_and_confirmation(self):
        a=self.agent(frequency='manual',rule='always')
        with self.assertRaises(ValueError):self.ctl.run({'id':a['id']})
        with patch('control20.generate',return_value={'summary':'Measured review','next_action':'Test a hook'}) as g:
            r=self.ctl.run({'id':a['id'],'confirm':True,'model':'qwen2.5:3b','local_only_confirm':True})
            self.assertEqual(r['result']['ai']['summary'],'Measured review');g.assert_called_once()
        with self.assertRaises(ValueError):self.agent(confirm=False,name='Unapproved')
    def test_audit_and_review_invalidation(self):
        p=self.draft();r=self.ctl.audit({'brand':'ugn'});self.assertEqual(r['flagged'],1)
        req=self.ctl.request_review({'id':p['id'],'confirm':True})
        self.assertEqual(req['id'],self.ctl.request_review({'id':p['id'],'confirm':True})['id'])
        with self.assertRaises(ValueError):self.ctl.decide({'id':req['id'],'decision':'approved','reviewer':'Owner'})
        self.ctl.decide({'id':req['id'],'decision':'approved','reviewer':'Owner','confirm':True})
        self.assertEqual(self.ctl.dashboard({'brand':'ugn'})['rows'][0]['review'],'approved')
        self.m.save_draft(dict(p,caption='Revised local caption'))
        self.assertEqual(self.ctl.dashboard({'brand':'ugn'})['rows'][0]['review'],'stale')
        r=self.ctl.request_review({'id':p['id'],'confirm':True})
        self.m.save_draft(dict(p,caption='Second edit'))
        with self.assertRaises(ValueError):self.ctl.decide({'id':r['id'],'decision':'approved','reviewer':'Owner','confirm':True})
        self.assertEqual(self.m.posts[0]['targets'][0]['status'],'draft')
    def test_campaign_clone_exact_review(self):
        a=self.draft();b=self.draft(title='Second',due=time.time()+2*86400)
        for p in self.m.posts:p.update(group_id='group',group_name='Original')
        self.m.posts[0]['targets'][0].update(status='published',receipt={'secret':'not copied'})
        self.m.save()
        req={'brand':'ugn','group':'group','start':time.time()+3600,'name':'New launch'}
        preview=self.ctl.clone_preview(req);self.assertEqual(len(preview['items']),2)
        with self.assertRaises(ValueError):self.ctl.clone(dict(preview,confirm=False))
        tamper=dict(preview,name='Changed',confirm=True)
        with self.assertRaises(ValueError):self.ctl.clone(tamper)
        out=self.ctl.clone(dict(preview,confirm=True));self.assertEqual(out['posts'],2)
        created=[p for p in self.m.posts if p.get('group_id')==out['group']]
        self.assertTrue(all(t['status']=='draft' and t['mode']=='manual' and 'receipt' not in t for p in created for t in p['targets']))
        self.assertAlmostEqual(created[1]['due']-created[0]['due'],86400,delta=2)
        with self.assertRaises(ValueError):self.ctl.clone(dict(preview,confirm=True))
    def test_backup_restore_new_profile_no_credentials_or_schedules(self):
        p=self.draft();self.draft(title='Scheduled')
        self.m.posts[1]['targets'][0].update(status='scheduled',account='PRIVATE-FINGERPRINT')
        self.m.posts[0]['targets'][0]['mode']='auto';self.m.posts[0]['targets'][0]['account']='PRIVATE-ACCOUNT'
        self.m.posts[0].update(group_id='sourcegroup',group_name='Launch',group_goal='Invite')
        self.m.save()
        self.marketing.save_kit('ugn',{'name':'Example Network','theme':'cosmic','cta':'Join today'})
        self.m.production['brand_voices']['ugn']={'tone':'energetic','audience':'Creators','guidelines':'Original'}
        self.a.segment_save({'brand':'ugn','name':'Creators','need':'Guides','platform':'discord','campaign':'Launch'})
        self.a.save_workflow({'brand':'ugn','name':'Weekly','steps':['report'],'frequency':'weekly','confirm':True})
        self.obs('one');self.obs('foreign',brand='fbnc')
        backup=self.ctl.export_backup({'brand':'ugn'});raw=json.dumps(backup);self.assertNotIn('PRIVATE-',raw);self.assertEqual(len(backup['drafts']),1)
        self.assertEqual(len(backup['observations']),1);self.assertEqual(backup['workflows'][0]['frequency'],'manual')
        with self.assertRaises(ValueError):self.ctl.restore({'archive':backup,'confirm':False})
        out=self.ctl.restore({'archive':backup,'confirm':True});new=out['brand'];self.assertNotEqual(new,'ugn')
        self.assertEqual(self.m.brands[new],BRANDS['ugn']);drafts=[p for p in self.m.posts if p['brand']==new]
        self.assertEqual(len(drafts),1);self.assertEqual(drafts[0]['targets'][0]['mode'],'manual');self.assertEqual(drafts[0]['targets'][0]['status'],'draft')
        self.assertNotEqual(drafts[0]['group_id'],'sourcegroup');self.assertEqual(self.marketing.state['brand_kits'][new]['cta'],'Join today')
        self.assertEqual(self.a.state['workflows'][-1]['frequency'],'manual');self.assertIsNone(self.m.config(new,'discord'))
        m=SocialManager(self.s,False);self.assertIn(new,m.brands)
    def test_bad_backup_does_not_mutate(self):
        self.draft();backup=self.ctl.export_backup({'brand':'ugn'});backup['drafts'][0]['targets']=[{'platform':'invalid','mode':'auto'}]
        before=copy.deepcopy(self.m.brands)
        with self.assertRaises(ValueError):self.ctl.restore({'archive':backup,'confirm':True})
        self.assertEqual(before,self.m.brands);self.assertEqual(len(self.m.posts),1)
    def test_platform_status_filters(self):
        self.draft(targets=[{'platform':'discord','mode':'manual'},{'platform':'instagram','mode':'manual'}]);self.draft(brand='fbnc')
        r=self.ctl.dashboard({'brand':'ugn','platform':'instagram','status':'draft'})
        self.assertEqual(r['total'],1);self.assertEqual(r['status_counts'],{'draft':2})
