import datetime as dt,io,json,tempfile,time,unittest,zipfile,struct
from pathlib import Path
from unittest.mock import patch
from fixtures import BRANDS
from growth_lab import hashtags,assistant,compare_pages,month_dates,campaign_template
from marketing import Marketing,metric_row,analyze_html
from social import SocialManager,PLATFORMS,validate
from studio import Studio
from profiles import save_profiles
from dependencies import ffmpeg_path
from bulk_creative import batch_values

class Preview13Tests(unittest.TestCase):
    def test_hashtags_relevant_and_bounded(self):
        p=dict(BRANDS['ugn'],tags='#Gaming #Gaming #Community')
        d=hashtags(p,'Gaming Tournament','x')
        self.assertEqual(len(d['tags']),2);self.assertEqual(len(set(d['tags'])),2)
        self.assertEqual(hashtags(p,'Gaming Tournament','discord')['tags'],[])
        self.assertIn('not live trends',d['note'])
        with self.assertRaises(ValueError):hashtags(p,'Topic','unknown')
    def test_assistant_evidence_and_local_ai_validation(self):
        row=metric_row({'date':'2026-11-12','platform':'discord','campaign':'Launch','impressions':100,'clicks':2,'engagements':4,'conversions':0})
        a=assistant(BRANDS['ugn'],'Invite players','Launch',[row])
        self.assertEqual(a['evidence']['rows'],1);self.assertEqual(len(a['steps']),3)
        self.assertEqual(assistant(BRANDS['ugn'],'Invite players','',[row])['evidence']['rows'],0)
        with patch('growth_lab.generate',return_value={'summary':'Plan','draft':'Original draft','steps':['One','Two','Three']}) as model:
            a=assistant(BRANDS['ugn'],'Invite players','Launch',[row],'test:local')
            self.assertEqual(a['mode'],'local AI');model.assert_called_once()
        with patch('growth_lab.generate',return_value={'summary':'Plan','draft':'Draft','steps':[]}):
            with self.assertRaises(ValueError):assistant(BRANDS['ugn'],'Invite players','Launch',[row],'test:local')
    def test_public_comparison_unavailable_not_zero(self):
        a='https://example.org/';b='https://example.com/';c='https://example.net/'
        weak=analyze_html(a,'<html><title>My community</title></html>')
        strong=analyze_html(b,'<html lang="en"><title>Other</title><meta name="description" content="A useful description"><h1>Other</h1></html>')
        with patch('marketing.audit',side_effect=[weak,strong,ValueError('unavailable')]) as audit:
            d=compare_pages(a,[b,c]);self.assertEqual(audit.call_count,3)
            self.assertNotIn('audit',d['pages'][2]);self.assertTrue(d['opportunities'])
            self.assertIn('not search ranking',d['note'])
        with patch('marketing.audit') as audit:
            with self.assertRaises(ValueError):compare_pages(a,['http://user:pass@example.com/'])
            audit.assert_not_called()
    def test_monthly_actual_dates_missing_and_snapshot(self):
        with tempfile.TemporaryDirectory() as d:
            m=Marketing(d);today=dt.date(2026,3,5)
            self.assertEqual(month_dates(today),('2026-02-01','2026-02-28','2026-01-01','2026-01-31'))
            self.assertIsNone(m.monthly_report(today))
            base={'platform':'discord','campaign':'Launch','impressions':100,'clicks':2,'engagements':3,'conversions':0}
            m.record([dict(base,date='2026-02-01'),dict(base,date='2026-01-31',impressions=50),dict(base,date='2026-01-01',impressions=30)])
            report=m.monthly_report(today);overall=report['performance']['overall']
            self.assertEqual(overall['previous']['totals']['impressions'],80);self.assertEqual(overall['previous']['days'],2);self.assertEqual(overall['change']['impressions'],20)
            m.record([dict(base,date='2026-02-01',impressions=200)])
            self.assertEqual(m.monthly_report(today),report)
            self.assertEqual(m.monthly_report(today,True)['performance']['overall']['current']['totals']['impressions'],200)
            self.assertEqual(len(Marketing(d).snapshot()['monthly_reports']),1)
    def test_reusable_campaign_no_date_or_credentials(self):
        with tempfile.TemporaryDirectory() as d:
            m=Marketing(d);data={'name':'Event','brand':'ugn','topic':'Game launch','goal':'Invite players','facts':'An original community','cta':'Join','days':3,'platforms':['discord','tiktok'],'auto_modes':True,'start':42,'token':'fake'}
            clean=campaign_template(data,BRANDS,PLATFORMS,validate)
            self.assertNotIn('start',clean);self.assertNotIn('auto_modes',clean);self.assertNotIn('token',clean)
            stored=m.save_campaign_template(clean)
            self.assertEqual(Marketing(d).snapshot()['campaign_templates'][0],stored)
            with self.assertRaises(ValueError):m.save_campaign_template(clean)
            m.remove_campaign_template(stored['id']);self.assertEqual(m.snapshot()['campaign_templates'],[])
    def test_batch_validation_and_no_partial_install(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);s=Studio(root,root/'comfy',False);m=SocialManager(s,False)
            item={'title':'Original event','highlight':'Example brand','cta':'Join','preset':'event','aspect':'square'}
            try:
                with self.assertRaises(ValueError):m.bulk_creatives({'items':[item,item],'confirm':False})
                with self.assertRaises(ValueError):batch_values({'items':[item]*7})
                with patch('bulk_creative.render_batch',side_effect=ValueError('failed')):
                    with self.assertRaises(ValueError):m.bulk_creatives({'items':[item,item],'confirm':True})
                self.assertEqual(m.assets,[]);self.assertEqual(list(m.exports.glob('*.zip')),[])
            finally:s.stop=True;s.wake.set();s.worker.join(2)
    def test_real_bulk_mp4_png_archive(self):
        try:ffmpeg_path()
        except ValueError:self.skipTest('FFmpeg unavailable')
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);s=Studio(root,root/'comfy',False);m=SocialManager(s,False)
            item={'title':'Launch event','highlight':'Example brand','cta':'Join today','preset':'launch','aspect':'square'}
            try:
                r=m.bulk_creatives({'items':[item,dict(item,title='Community event',preset='event')],'confirm':True})
                self.assertEqual(r['count'],2);self.assertEqual(len(m.assets),2);self.assertEqual(m.posts,[])
                self.assertEqual(m.creative_batches()[0]['id'],r['id'])
                archive=m.exports/('creative-'+r['id']+'.zip')
                with zipfile.ZipFile(archive) as z:
                    self.assertIsNone(z.testzip());self.assertEqual(len(z.namelist()),5)
                    for i in ['01','02']:
                        image=z.read(i+'/thumbnail.png');self.assertEqual(image[:8],b'\x89PNG\r\n\x1a\n');self.assertEqual(struct.unpack('>II',image[16:24]),(1280,720))
                        self.assertEqual(z.read(i+'/promo.mp4')[4:8],b'ftyp')
                    manifest=json.loads(z.read('manifest.json'));self.assertEqual([v['asset'] for v in manifest['variants']],r['assets'])
            finally:s.stop=True;s.wake.set();s.worker.join(2)
