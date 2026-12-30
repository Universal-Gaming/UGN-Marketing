import datetime as dt,hashlib,json,subprocess,tempfile,time,unittest,zipfile
from pathlib import Path
from unittest.mock import patch
import test_preview21
from intelligence23 import Intelligence,budget_scenario,growth_report
from backup21 import create_backup,verify_backup,restore_backup
from fixtures import BRANDS
from dependencies import ffmpeg_path
from timeline import probe
from automation19 import period_bounds

class Preview23Tests(unittest.TestCase):
    setUp=test_preview21.Preview21Tests.setUp
    tearDown=test_preview21.Preview21Tests.tearDown
    manager=test_preview21.Preview21Tests.manager
    stop=test_preview21.Preview21Tests.stop
    record=test_preview21.Preview21Tests.record
    import_data=test_preview21.Preview21Tests.import_data
    def intelligence(self):return Intelligence(self.m,self.marketing,self.ctl,self.st,False)
    def test_competitor_snapshots_scope_and_changes(self):
        i=self.intelligence()
        def result(passed):
            return {'pages':[{'role':'own','requested_url':BRANDS['ugn']['site'],'audit':{'checks':[{'name':'Title','pass':passed}]}},{'role':'competitor','requested_url':'https://competitor.example/','error':'unavailable'}],'opportunities':[],'checked_at':'2020-01-01','note':'HTML only'}
        req={'brand':'ugn','urls':['https://competitor.example/'],'notes':'Original observation','confirm':True}
        with patch('growth_lab.compare_pages',side_effect=[result(False),result(True)]):
            self.assertEqual(i.competitor_scan(req)['changes'],[])
            r=i.competitor_scan(req);self.assertEqual(r['changes'][0]['changed'][0],{'check':'Title','previous':False,'current':True});self.assertFalse(r['changes'][1]['comparable'])
        self.assertEqual(len(i.snapshot({'brand':'ugn'})['competitors']),2);self.assertFalse(i.snapshot({'brand':'fbnc'})['competitors'])
    def test_editorial_plan_review_and_replay(self):
        i=self.intelligence();req={'brand':'ugn','name':'Creator calendar','topic':'Original event','facts':'A verified community project','cta':'Join today','count':7,'pillars':['education','community'],'platforms':['discord','youtube'],'start':(dt.date.today()+dt.timedelta(days=1)).isoformat()}
        r=i.plan_preview(req);self.assertEqual(len(r['pack']['items']),7);self.assertEqual(r['pack']['items'][1]['platform'],'youtube')
        r['pack']['items'][0]['caption']='Tampered'
        with self.assertRaises(ValueError):i.plan_apply(dict(r,confirm=True))
        r=i.plan_preview(req)
        # Browser JSON.stringify writes whole-second epoch values as integers.
        for item in r['pack']['items']:item['due']=int(item['due'])
        r=json.loads(json.dumps(r));self.assertEqual(i.plan_apply(dict(r,confirm=True))['count'],7)
        with self.assertRaises(ValueError):i.plan_apply(dict(r,confirm=True))
        self.assertTrue(all(p['targets'][0]['status']=='draft' and p['targets'][0]['mode']=='manual' for p in self.m.posts))
        with patch('intelligence23.generate',return_value={'angles':{'education':'Learn','community':'Explore'}}):
            r=i.plan_preview(dict(req,model='qwen2.5:3b',local_only_confirm=True));self.assertEqual(r['pack']['mode'],'local AI angles')
    def test_budget_integer_allocation(self):
        r=budget_scenario({'currency':'USD','cents':10001,'targets':[{'platform':'discord','weight':1,'mode':'CPC','low':50,'high':100},{'platform':'youtube','weight':2,'mode':'CPM','low':100,'high':200}]})
        self.assertEqual(sum(t['allocated_cents'] for t in r['allocations']),10001);self.assertEqual(r['allocations'][0]['allocated_cents'],3334);self.assertEqual(r['allocations'][1]['unit'],'impressions')
        with self.assertRaises(ValueError):budget_scenario({'currency':'USD','cents':100,'targets':[{'platform':'discord','weight':1,'mode':'CPC','low':0,'high':100}]})
    def test_comparison_requires_evidence_and_scopes_brand(self):
        i=self.intelligence();group='test-group'
        posts=[]
        for title in ('Variant A','Variant B'):
            p=self.m.save_draft({'brand':'ugn','title':title,'caption':'Original','due':time.time()+3600,'targets':[{'platform':'discord'}]})
            self.m.get(p['id'])['group_id']=group;posts.append(p)
        req={'brand':'ugn','group':group,'platform':'discord','days':90}
        self.import_data([self.record(posts[0]['id'],impressions=1000,clicks=200)])
        self.assertIsNone(i.compare(req)['observed_leader'])
        self.import_data([self.record(posts[1]['id'],impressions=1000,clicks=10)])
        r=i.compare(req);self.assertEqual(r['observed_leader'],posts[0]['id'])
        with patch('intelligence23.generate',return_value={'recommendation':'Test an original hook with a comparable audience.'}):
            self.assertIn('original hook',i.compare(dict(req,model='qwen2.5:3b',local_only_confirm=True))['recommendation'])
        with self.assertRaises(ValueError):i.compare(dict(req,brand='fbnc'))
    def test_period_report_auto_dedupe_missing_coverage(self):
        i=self.intelligence();day=dt.date.today();start,end=period_bounds('weekly',day);ps,pe=period_bounds('weekly',start)
        self.import_data([self.record('now',published=start.isoformat()+'T10:00',engagements=9),self.record('prior',published=ps.isoformat()+'T10:00')])
        with self.assertRaises(ValueError):i.report_settings({'brand':'ugn','enabled':True,'period':'weekly'})
        i.report_settings({'brand':'ugn','enabled':True,'period':'weekly','confirm':True});i.tick(day);r=i.snapshot({'brand':'ugn'})['reports'][0]
        self.assertEqual(r['total']['current']['observations'],1);self.assertEqual(r['total']['change']['impressions'],0);self.assertIsNone(r['total']['change']['engagements'])
        i.tick(day);self.assertEqual(i.snapshot({'brand':'ugn'})['reports'],[r]);self.assertFalse(i.snapshot({'brand':'fbnc'})['reports'])
    def test_motion_actual_original_audio_and_source_unchanged(self):
        i=self.intelligence();src=Path(self.tmp.name)/'fixture.mp4';ff=ffmpeg_path()
        subprocess.run([ff,'-hide_banner','-loglevel','error','-y','-f','lavfi','-i','color=c=purple:s=160x120:r=24','-f','lavfi','-i','anullsrc=r=44100:cl=stereo','-t','2','-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac',str(src)],check=True)
        raw=src.read_bytes()
        with src.open('rb') as stream:key=self.m.import_video('original.mp4',stream,len(raw))
        req={'brand':'ugn','asset':key,'headline':'Creator event','style':'lower-third','aspect':'square','confirm':True}
        r=i.motion(req);out=self.m.asset_path(r['asset']);duration,audio=probe(ff,out);self.assertTrue(audio);self.assertAlmostEqual(duration,2,places=1);self.assertEqual(self.m.asset_path(key).read_bytes(),raw)
        with self.assertRaises(ValueError):i.motion(dict(req,headline=r'{\bad}'))
    def test_diagnostics_read_only(self):
        i=self.intelligence();p=self.m.save_draft({'brand':'ugn','title':'Original','caption':'Caption','due':time.time()+3600,'targets':[{'platform':'discord'}]})
        row=self.m.get(p['id']);row['asset']='u:'+'a'*32;row['targets'][0]['status']='needs_review';old=json.dumps(self.m.posts)
        r=i.diagnostics({'brand':'ugn'});self.assertEqual(len(r['missing_media']),1);self.assertEqual(len(r['publish_review']),1);self.assertEqual(json.dumps(self.m.posts),old)
    def test_backup_verify_no_restore_and_pause_reports(self):
        root=Path(self.tmp.name)/'source';root.mkdir();data=root/'data';data.mkdir();brand='a'*32
        (data/'profiles.json').write_text(json.dumps({brand:BRANDS['ugn']}))
        (data/'social.json').write_text(json.dumps({'posts':[],'assets':[],'production':{'intelligence23':{'report_settings':{brand:{'enabled':True,'period':'both'}}}}}))
        media=data/'social-assets';media.mkdir();(media/('b'*32+'.mp4')).write_bytes(b'original')
        archive=Path(self.tmp.name)/'backup.zip';create_backup(root,archive,True);original=archive.read_bytes()
        r=verify_backup(archive);self.assertEqual(r['entries'],3);self.assertEqual(archive.read_bytes(),original)
        dest=Path(self.tmp.name)/'fresh';dest.mkdir();restore_backup(dest,archive)
        self.assertFalse(json.loads((dest/'data'/'social.json').read_text())['production']['intelligence23']['report_settings'][brand]['enabled'])
        bad=Path(self.tmp.name)/'bad.zip'
        with zipfile.ZipFile(archive) as z,zipfile.ZipFile(bad,'w') as out:
            for name in z.namelist():out.writestr(name,b'edited!!' if name.endswith('.mp4') else z.read(name))
        with self.assertRaises(ValueError):verify_backup(bad)
