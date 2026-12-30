import copy,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
from campaigns import campaign_reports
from storyboards import Storyboards
from social import SocialManager
from studio import Studio
from profiles import save_profiles
from fixtures import BRANDS

class Preview5Tests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();root=Path(self.temp.name)
        self.s=Studio(root,root/'comfy',False);save_profiles(self.s.data,BRANDS);self.m=SocialManager(self.s,False)
        self.b=Storyboards(self.m,False)
    def tearDown(self):
        self.s.stop=True;self.s.wake.set();self.s.worker.join(2);self.temp.cleanup()
    def brief(self,**kw):
        d=dict(brand='ugn',topic='Launch',goal='Invite players',facts='Original community event.',cta='Join today',days=7,start=time.time()+3600,platforms=['discord','youtube']);d.update(kw);return self.m.brief(d)
    def story(self,**kw):
        d=dict(title='Promo',scenes=['Opening landscape','Closing landscape'],aspect='wide',frames=33,confirm=True);d.update(kw);return self.b.create(d)
    def test_brief_batch_and_persistence(self):
        p=self.brief();self.assertEqual(len(p),7);self.assertEqual(len({x['group_id'] for x in p}),1)
        self.assertTrue(all(x['targets'][0]['status']=='draft' and x['targets'][0]['mode']=='manual' for x in p))
        self.assertEqual(p[1]['due']-p[0]['due'],86400)
        self.assertIn('Original community event.',p[0]['caption'])
        self.assertEqual(len(SocialManager(self.s,False).posts),7)
        with self.assertRaises(ValueError):self.brief(days=31)
        with self.assertRaises(ValueError):self.brief(platforms=['discord','discord'])
        self.assertEqual(len(self.m.posts),7)
    def test_report_matches_receipt_only_and_latest(self):
        p=self.brief(days=3);self.m.posts[0]['targets'][1].update(status='published',receipt={'id':'abcdefghijk'})
        snap=dict(platform='youtube',id='abcdefghijk',url='https://www.youtube.com/watch?v=abcdefghijk',checked_at='2026-12-30T00:00:00Z',counts={'Views':20,'Likes':None})
        report=campaign_reports(self.m.posts,[snap,dict(snap,counts={'Views':10}),dict(snap,id='zzzzzzzzzzz')])[0]
        self.assertEqual(report['destinations']['youtube'],{'published':1,'draft':2})
        self.assertEqual(len(report['public_posts']),1);self.assertEqual(report['public_posts'][0]['counts'],{'Views':20,'Likes':None})
        self.assertEqual(campaign_reports(p,[])[0]['public_posts'],[])
    def test_storyboard_sequential_state_and_assembly(self):
        with self.assertRaises(ValueError):self.story()
        with self.s.lock:self.s.enabled=True
        # Stop real GPU worker; only the mocked jobs below may advance.
        self.s.stop=True;self.s.wake.set();self.s.worker.join(2)
        with self.assertRaises(ValueError):self.story(confirm=False)
        created=self.story()
        with self.assertRaises(ValueError):self.story()
        def submit(payload):
            j={'id':str(len(self.s.jobs)+1)*32,'status':'queued','stage':'Queued'}
            self.s.jobs.append(j);return j
        with patch.object(self.s,'submit',side_effect=submit) as mocked,patch.object(self.m,'montage',return_value='u:'+'a'*32) as montage:
            self.b.tick();self.b.tick();self.assertEqual(mocked.call_count,1)
            self.s.jobs[0]['status']='complete';self.b.tick();self.assertEqual(mocked.call_count,2)
            self.s.jobs[1]['status']='complete';self.b.tick();self.b.tick();montage.assert_called_once()
            self.assertEqual(montage.call_args.args[0]['assets'],['g:'+'1'*32,'g:'+'2'*32])
        self.assertEqual(self.b.snapshot()[0]['status'],'complete');self.assertEqual(Storyboards(self.m,False).snapshot()[0]['asset'],'u:'+'a'*32)
        self.assertEqual(self.m.posts,[])
    def test_storyboard_interrupted_or_cancelled(self):
        self.s.enabled=True;self.s.stop=True;self.s.wake.set();self.s.worker.join(2)
        p=self.story()
        self.b.manage({'id':p['id'],'action':'cancel'})
        self.assertEqual(self.b.snapshot()[0]['status'],'cancelled')
        p=self.story();self.b.items[-1]['status']='submitting';self.b.save()
        recovered=Storyboards(self.m,False)
        self.assertEqual(recovered.snapshot()[-1]['status'],'failed')
