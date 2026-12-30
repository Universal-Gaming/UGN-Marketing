import io,json,os,shutil,subprocess,tempfile,time,unittest,wave
from pathlib import Path
from unittest.mock import patch
from publishers import telegram_credentials,telegram_publish,PublishRejected,PublishUncertain
from narration import voices,synthesize
from marketing import recommendations,metric_row
from social import SocialManager,template,caption_for
from studio import Studio
from profiles import save_profiles
from fixtures import BRANDS

TOKEN='123456789:'+'x'*35
CHAT=-1001234567890
BOT={'id':123456789,'is_bot':True}
CHANNEL={'id':CHAT,'type':'channel','title':'Example Channel','username':'examplechannel'}
ADMIN={'status':'administrator','can_post_messages':True}
CFG={'token':TOKEN,'chat_id':CHAT,'bot_id':BOT['id'],'channel_title':'Example Channel'}
def result(x):return ({'ok':True,'result':x},{})
class Preview7Tests(unittest.TestCase):
 def test_telegram_verify_channel_only(self):
    with patch('publishers.request',side_effect=[result(BOT),result(CHANNEL),result(ADMIN)]) as req:
        self.assertEqual(telegram_credentials(TOKEN,'@examplechannel'),CFG)
        self.assertEqual([c.args[0].rsplit('/',1)[-1] for c in req.call_args_list],['getMe','getChat','getChatMember'])
    with patch('publishers.request',side_effect=[result(BOT),result(dict(CHANNEL,type='private'))]):
        with self.assertRaises(PublishRejected):telegram_credentials(TOKEN,'@examplechannel')
    with patch('publishers.request',side_effect=[result(BOT),result(CHANNEL),result(dict(ADMIN,can_post_messages=False))]):
        with self.assertRaises(PublishRejected):telegram_credentials(TOKEN,'@examplechannel')
 def test_telegram_post_text_and_video_receipts(self):
    message={'message_id':42,'chat':CHANNEL}
    with patch('publishers.telegram_credentials',return_value=CFG),patch('publishers.request',return_value=result(message)) as req:
        receipt=telegram_publish(CFG,'Hello',None)
        self.assertEqual(receipt['url'],'https://t.me/examplechannel/42');self.assertTrue(req.call_args.kwargs['publish'])
        self.assertEqual(json.loads(req.call_args.args[2])['chat_id'],CHAT)
    with tempfile.TemporaryDirectory() as root:
        p=Path(root)/'demo.mp4';p.write_bytes(b'fixture')
        with patch('publishers.telegram_credentials',return_value=CFG),patch('publishers.request',return_value=result(message)) as req:
            telegram_publish(CFG,'Hello',p)
            self.assertTrue(req.call_args.args[0].endswith('/sendVideo'));self.assertIn(b'filename="UGN-promo.mp4"',req.call_args.args[2])
    with patch('publishers.telegram_credentials',return_value=CFG),patch('publishers.request',return_value=result({'message_id':42,'chat':{'id':-100999999999}})):
        with self.assertRaises(PublishUncertain):telegram_publish(CFG,'Hello',None)
 def test_telegram_scheduler_secret_and_binding(self):
    with tempfile.TemporaryDirectory() as d:
        root=Path(d);s=Studio(root,root/'comfy',False);save_profiles(s.data,BRANDS);m=SocialManager(s,False)
        try:
            with patch('social.telegram_credentials',return_value=CFG):m.connect_telegram('ugn',TOKEN,'@examplechannel')
            self.assertNotIn(TOKEN,json.dumps(m.snapshot()));self.assertIn('Example Channel',m.snapshot()['telegram_destinations']['ugn'])
            p=template('ugn','Hello',BRANDS);p.update(due=time.time()+5,targets=[{'platform':'telegram','mode':'auto'}]);p=m.save_draft(p);m.schedule(p['id'],True)
            with patch('social.telegram_publish',return_value={'id':'42','url':'https://t.me/examplechannel/42','detail':'Confirmed'}) as send:m.tick(p['due']+1);m.tick(p['due']+2);send.assert_called_once()
            self.assertEqual(m.get(p['id'])['targets'][0]['status'],'published')
            self.assertLessEqual(len(caption_for('ugn','x'*1800,'telegram',BRANDS)),1024)
        finally:s.stop=True;s.wake.set();s.worker.join(2)
 def test_recommendations_do_not_compare_sparse_or_missing(self):
    def row(platform,impressions,clicks):return metric_row({'date':'2026-12-30','campaign':'Launch','platform':platform,'impressions':impressions,'clicks':clicks,'engagements':0,'conversions':0})
    report=recommendations([row('discord',200,20),row('telegram',200,8),row('youtube',10,9)],'Launch')
    self.assertEqual(report['rows'],3);self.assertIn('discord has the highest observed CTR (10.00%)',report['advice'][0])
    self.assertIn('At least two',recommendations([row('discord',5,1)],'Launch')['advice'][0])
    self.assertEqual(recommendations([],'Launch')['rows'],0)
 def test_real_mux_with_silent_test_wave_and_original_preserved(self):
    ffmpeg=shutil.which('ffmpeg')
    if not ffmpeg:
        try:import imageio_ffmpeg;ffmpeg=imageio_ffmpeg.get_ffmpeg_exe()
        except ImportError:self.skipTest('FFmpeg unavailable')
    with tempfile.TemporaryDirectory() as d:
        root=Path(d);s=Studio(root,root/'comfy',False);m=SocialManager(s,False);src=root/'demo.mp4'
        try:
            subprocess.run([ffmpeg,'-hide_banner','-loglevel','error','-y','-f','lavfi','-i','color=c=blue:s=160x120:r=12','-t','1','-c:v','libx264','-pix_fmt','yuv420p',str(src)],check=True)
            raw=src.read_bytes();key=m.import_video(src.name,io.BytesIO(raw),len(raw))
            def fake(data,path):
                with wave.open(str(path),'wb') as w:w.setparams((1,2,16000,8000,'NONE','not compressed'));w.writeframes(b'\0'*16000)
                return .5
            with patch('narration.synthesize',side_effect=fake):
                r=m.narration({'mode':'video','asset':key,'text':'Demo'});w=m.narration({'mode':'wav','text':'Demo'})
            self.assertTrue(m.asset_path(r['asset']).is_file());self.assertEqual(m.asset_path(key).read_bytes(),raw);self.assertTrue(m.assets[-1]['synthetic'])
            self.assertTrue((m.narrations/w['url'].split('/')[-1]).is_file())
            subprocess.run([ffmpeg,'-hide_banner','-loglevel','error','-i',str(m.asset_path(r['asset'])),'-f','null','-'],check=True)
        finally:s.stop=True;s.wake.set();s.worker.join(2)
 @unittest.skipUnless(os.name=='nt','Windows speech API only')
 def test_windows_speech_if_voice_installed(self):
    available=voices()
    if not available:self.skipTest('No Windows desktop speech voices installed')
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)/'hello.wav';self.assertGreater(synthesize({'text':'UGN Marketing test.','voice':available[0],'rate':0},p),0)
