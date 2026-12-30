import copy,datetime as dt,json,tempfile,time,unittest
from unittest.mock import patch
from command18 import CommandCenter
from marketing import Marketing
from social import SocialManager
from fixtures import BRANDS
import test_preview14,test_preview16

class Preview18Tests(unittest.TestCase):
    manager=test_preview14.Preview14Tests.manager
    stop=test_preview14.Preview14Tests.stop
    fixture=test_preview16.Preview16Tests.fixture
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.s,self.m=self.manager(self.tmp.name)
        self.marketing=Marketing(self.s.data)
        self.c=CommandCenter(self.m,self.marketing,False)
        self.brief={'brand':'ugn','topic':'Launch','goal':'Invite new members','facts':'Verified community feature','cta':'Join today','platforms':['discord'],'days':7,'zone':'UTC'}
    def tearDown(self):
        self.c.stop.set();self.stop(self.s);self.tmp.cleanup()
    def record(self,ref,days=7,**kw):
        stamp=(dt.date.today()-dt.timedelta(days=days)).isoformat()+'T10:00'
        return self.c.add_observation(dict({'brand':'ugn','platform':'discord','reference':ref,'published':stamp,'zone':'UTC','impressions':100,'clicks':10},**kw))
    def test_observations_deduplicate_and_scope(self):
        self.record('one',14);self.record('two');self.record('one',14,impressions=200,clicks=40);self.record('one',14,brand='fbnc',clicks=50)
        r=self.c.posting_slots({'brand':'ugn','zone':'UTC','platform':'discord'})
        self.assertEqual(r['observations'],2);self.assertTrue(r['slots'][0]['eligible']);self.assertEqual(r['slots'][0]['ctr'],16.67)
        dash={v['brand']:v for v in self.c.dashboard({'days':30})['communities']}
        self.assertEqual(dash['ugn']['impressions'],300);self.assertEqual(dash['fbnc']['impressions'],100);self.assertIsNone(dash['craft']['impressions'])
        with self.assertRaises(ValueError):self.record('invalid',clicks=101)
        self.c.remove_observation({'brand':'ugn','platform':'discord','reference':'one'})
        self.assertEqual(self.c.posting_slots({'brand':'ugn','zone':'UTC'})['observations'],1)
    def test_assistant_and_strategy_creation(self):
        self.record('one',14);self.record('two')
        with patch('command18.generate',return_value={'summary':'Test verified features','steps':['Create drafts','Compare hooks','Review evidence']}) as gen:
            with self.assertRaises(ValueError):self.c.plan(dict(self.brief,model='qwen2.5:3b'))
            r=self.c.plan(dict(self.brief,days=90,model='qwen2.5:3b',local_only_confirm=True));gen.assert_called_once()
        self.assertEqual(len(r['plan']),90);self.assertEqual(len(set(v['focus'] for v in r['plan'])),90);self.assertEqual(len(r['posting_slots']),1)
        posts=self.m.strategy_create({'id':r['id'],'confirm':True})
        self.assertEqual(len(posts),90);self.assertTrue(all(t['mode']=='manual' and t['status']=='draft' for p in posts for t in p['targets']))
        with self.assertRaises(ValueError):self.m.strategy_create({'id':r['id'],'confirm':True})
    def test_ab_controlled_comparison_and_persistence(self):
        data=dict(self.brief,platform='discord')
        with self.assertRaises(ValueError):self.c.create_ab(data)
        r=self.c.create_ab(dict(data,confirm=True))
        a,b=[r['variants'][k]['caption'] for k in ['A','B']]
        self.assertNotEqual(a,b);self.assertEqual(a.split('\n\n',1)[1],b.split('\n\n',1)[1])
        self.assertEqual(len(self.m.posts),2);self.assertTrue(all(p['targets'][0]['status']=='draft' and p['targets'][0]['mode']=='manual' for p in self.m.posts))
        self.c.record_ab({'id':r['id'],'variant':'A','impressions':1000,'clicks':200})
        result=self.c.record_ab({'id':r['id'],'variant':'B','impressions':1000,'clicks':20})
        self.assertEqual(result['comparison']['observed_leader'],'A')
        result=self.c.record_ab({'id':r['id'],'variant':'A','impressions':1000,'clicks':20})
        self.assertIsNone(result['comparison']['observed_leader'])
        self.assertEqual(CommandCenter(SocialManager(self.s,False),self.marketing,False).snapshot()['ab_tests'][0]['comparison']['reason'],result['comparison']['reason'])
    def test_calendar_ticket_roundtrip_and_stale(self):
        self.c.create_ab(dict(self.brief,platform='discord',confirm=True))
        r=self.c.calendar_preview({'brand':'ugn','zone':'UTC','hour':10})
        self.assertEqual(len(r['changes']),2)
        tampered=copy.deepcopy(r);tampered['changes'][0]['to']+=7200
        with self.assertRaises(ValueError):self.c.calendar_apply(dict(tampered,confirm=True))
        with self.assertRaises(ValueError):self.c.calendar_apply(r)
        # JavaScript serializes integral floats as integers.
        wire=json.loads(json.dumps(r))
        for item in wire['changes']:item['to']=int(item['to'])
        self.assertEqual(self.c.calendar_apply(dict(wire,confirm=True))['count'],2)
        self.assertTrue(all(p['targets'][0]['status']=='draft' for p in self.m.posts))
        with self.assertRaises(ValueError):self.c.calendar_apply(dict(r,confirm=True))
    def test_competitor_guidance(self):
        with self.assertRaises(ValueError):self.c.compare_strategy({'brand':'ugn'})
        r=self.c.compare_strategy({'brand':'ugn','notes':'Observed short tutorials and community questions.'})
        self.assertIn('not independently verified',r['suggestions'][-1]['evidence'])
        report={'checked_at':'test','pages':[{'role':'own','requested_url':BRANDS['ugn']['site'],'audit':{}},{'role':'competitor','requested_url':'https://other.test','audit':{'ok':True}}],'opportunities':[{'check':'Title','competitors_passing':1,'action':'Improve the title.'}]}
        with patch.object(self.marketing,'snapshot',return_value={'competitor_reports':[report]}):
            r=self.c.compare_strategy({'brand':'ugn','report':'test'});self.assertEqual(r['suggestions'][0]['action'],'Improve the title.')
            report['pages'][0]['requested_url']='https://wrong.test'
            with self.assertRaises(ValueError):self.c.compare_strategy({'brand':'ugn','report':'test'})
    def test_queue_actual_render_and_restart_recovery(self):
        src=self.fixture(self.tmp.name)
        with src.open('rb') as f:asset=self.m.import_video('source.mp4',f,src.stat().st_size)
        req=dict(self.brief,asset=asset,length=5,reframe='fit')
        with self.assertRaises(ValueError):self.c.enqueue({'jobs':[req]})
        jobs=self.c.enqueue({'jobs':[req,req],'confirm':True})
        self.c.queue_manage({'id':jobs[1]['id'],'action':'cancel'})
        with patch.object(self.m,'campaign_package',side_effect=ValueError('Another media task is running.')):self.c.tick()
        self.assertEqual(self.c.snapshot()['production_queue'][0]['status'],'queued')
        self.c.tick()
        q=self.c.snapshot()['production_queue'];self.assertEqual(q[0]['status'],'complete',q[0]);self.assertEqual(q[0]['result']['draft_count'],7);self.assertEqual(q[1]['status'],'cancelled')
        self.assertEqual(self.m.production['campaign_packages'][0]['queue_id'],jobs[0]['id']);self.assertEqual(len(self.m.posts),7)
        self.m.production['production_queue'][0]['status']='running';self.m.save()
        c=CommandCenter(SocialManager(self.s,False),self.marketing,False)
        self.assertEqual(c.snapshot()['production_queue'][0]['status'],'complete');self.assertEqual(len(c.m.posts),7)
    def test_changed_brand_queue_fails_before_render(self):
        row=self.c.enqueue({'jobs':[self.brief],'confirm':True})[0]
        self.m.update_profile('ugn',dict(BRANDS['ugn'],name='Changed network'))
        with patch.object(self.m,'campaign_package') as render:
            self.c.tick();render.assert_not_called()
        self.assertEqual(self.c.snapshot()['production_queue'][0]['status'],'failed')
