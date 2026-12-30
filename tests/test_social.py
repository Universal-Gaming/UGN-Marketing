import io,json,tempfile,time,threading,unittest,zipfile,urllib.request,urllib.error,shutil,subprocess
from pathlib import Path
from unittest.mock import patch
from studio import Studio,Handler,ThreadingHTTPServer
from social import SocialManager,template,caption_for,validate
from fixtures import BRANDS
from profiles import save_profiles
from publishers import check_webhook,discord_publish,youtube_publish,PublishUncertain,PublishRejected

WEBHOOK='https://discord.com/api/webhooks/123456/token_abc'
class SocialTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();root=Path(self.temp.name)
        self.s=Studio(root,root/'comfy',False);save_profiles(self.s.data,BRANDS);self.m=SocialManager(self.s,False)
    def tearDown(self):
        self.s.stop=True;self.s.wake.set();self.s.worker.join(2);self.temp.cleanup()
    def draft(self,targets=None,**kw):
        p=template('fbnc','Explore the network',BRANDS);p.update(due=time.time()+20,targets=targets or [{'platform':'discord','mode':'manual'}],**kw)
        return self.m.save_draft(p)
    def test_weekly_drafts_and_validation(self):
        self.assertEqual(len(self.m.weekly(time.time()+3600)),7)
        self.assertTrue(all(all(t['status']=='draft' for t in p['targets']) for p in self.m.posts))
        with self.assertRaises(ValueError):self.draft([{'platform':'tiktok','mode':'auto'}])
        with self.assertRaises(ValueError):self.draft([{'platform':'discord','mode':'auto'},{'platform':'discord','mode':'manual'}])
        self.assertLessEqual(len(caption_for('fbnc','test '*400,'x',BRANDS)),280)
    def test_approval_and_manual_schedule(self):
        p=self.draft()
        with self.assertRaises(ValueError):self.m.schedule(p['id'],False)
        self.m.schedule(p['id'],True);self.m.tick(p['due']-1)
        self.assertEqual(self.m.get(p['id'])['targets'][0]['status'],'scheduled')
        self.m.tick(p['due']+1);self.assertEqual(self.m.get(p['id'])['targets'][0]['status'],'manual_ready')
        self.m.mark_manual(p['id'],'discord');self.assertEqual(self.m.get(p['id'])['targets'][0]['status'],'published_manual')
        d=self.m.duplicate(p['id']);self.assertNotEqual(d['id'],p['id']);self.assertEqual(d['targets'][0]['status'],'draft')
    def test_discord_automatic_exactly_once(self):
        self.m.connect_discord('fbnc',WEBHOOK)
        p=self.draft([{'platform':'discord','mode':'auto'}])
        self.m.schedule(p['id'],True)
        with patch('social.discord_publish',return_value={'id':'1','url':'','detail':'Confirmed'}) as pub:
            self.m.tick(p['due']-1);pub.assert_not_called()
            self.m.tick(p['due']+1);self.m.tick(p['due']+2)
            pub.assert_called_once()
        self.assertEqual(self.m.get(p['id'])['targets'][0]['status'],'published')
        self.assertNotIn('token_abc',json.dumps(self.m.snapshot()))
        self.assertNotIn('account',self.m.snapshot()['posts'][0]['targets'][0])
    def test_account_change_and_uncertain(self):
        self.m.connect_discord('fbnc',WEBHOOK)
        p=self.draft([{'platform':'discord','mode':'auto'}]);self.m.schedule(p['id'],True)
        self.m.connect_discord('fbnc',WEBHOOK+'new')
        with patch('social.discord_publish') as pub:
            self.m.tick(p['due']+1);pub.assert_not_called()
        self.assertEqual(self.m.get(p['id'])['targets'][0]['status'],'needs_review')
        q=self.draft([{'platform':'discord','mode':'auto'}]);self.m.schedule(q['id'],True)
        with patch('social.discord_publish',side_effect=PublishUncertain('Unknown')) as pub:
            self.m.tick(q['due']+1);self.m.tick(q['due']+2);pub.assert_called_once()
        self.assertEqual(self.m.get(q['id'])['targets'][0]['status'],'needs_review')
    def test_late_and_restart_recovery(self):
        self.m.connect_discord('fbnc',WEBHOOK)
        p=self.draft([{'platform':'discord','mode':'auto'}]);self.m.schedule(p['id'],True)
        with patch('social.discord_publish') as pub:
            self.m.tick(p['due']+86401);pub.assert_not_called()
        self.assertEqual(self.m.get(p['id'])['targets'][0]['status'],'needs_review')
        self.m.get(p['id'])['targets'][0]['status']='sending';self.m.save()
        recovered=SocialManager(self.s,False)
        self.assertEqual(recovered.get(p['id'])['targets'][0]['status'],'needs_review')
    def test_import_export(self):
        # Minimal ftyp fixture; no claim of actual playable imported video.
        raw=b'\x00\x00\x00\x18ftypisom'+b'\x00'*20
        asset=self.m.import_video('example.mp4',io.BytesIO(raw),len(raw))
        p=self.draft(asset=asset)
        z=self.m.export(p['id'],'all')
        with zipfile.ZipFile(z) as pack:
            self.assertIn('discord/caption.txt',pack.namelist())
            self.assertEqual(pack.read('video.mp4'),raw)
        with self.assertRaises(ValueError):self.m.import_video('bad.mp4',io.BytesIO(b'x'*30),30)
    def test_integrated_render_wait_attach(self):
        self.s.enabled=True
        p=self.draft(render=True)
        self.m.schedule(p['id'],True)
        j={'id':'a'*32,'status':'queued','stage':'Queued','prompt':'Test'}
        with patch.object(self.s,'submit',return_value=j) as submit:
            # Worker is disabled for this integration fixture; persist fake job.
            with self.s.lock:self.s.jobs.append(j)
            self.m.tick(p['due']-10);self.m.tick(p['due']+1);submit.assert_called_once()
            self.assertEqual(self.m.get(p['id'])['targets'][0]['status'],'waiting_media')
            j['status']='complete';(self.s.output/(j['id']+'.mp4')).write_bytes(b'video')
            self.m.tick(p['due']+2)
        result=self.m.get(p['id'])
        self.assertEqual(result['asset'],'g:'+j['id']);self.assertEqual(result['targets'][0]['status'],'manual_ready')
        self.s.enabled=False
    def test_webhook_and_youtube_request_shape(self):
        for bad in ['http://discord.com/api/webhooks/1/x','https://attacker.example/api/webhooks/1/x','https://discord.com.evil.example/api/webhooks/1/x']:
            with self.assertRaises(ValueError):check_webhook(bad)
        with patch('publishers.request',return_value=({'id':'123','channel_id':'456','guild_id':'789'},{})) as req:
            result=discord_publish(WEBHOOK,'Hello @everyone',None)
            payload=json.loads(req.call_args.args[2]);self.assertEqual(payload['allowed_mentions'],{'parse':[]});self.assertEqual(result['id'],'123')
        file=Path(self.temp.name)/'x.mp4';file.write_bytes(b'video')
        with patch('publishers.refresh_google',return_value='testtoken'),patch('publishers.request',side_effect=[({}, {'Location':'https://www.googleapis.com/upload/youtube/v3/videos?upload_id=x'}),({'id':'abcdef123'}, {})]) as req:
            result=youtube_publish({}, {'title':'UGN clip','privacy':'private','made_for_kids':False,'synthetic':True},'caption',file)
            meta=json.loads(req.call_args_list[0].args[2])
            self.assertEqual(meta['status']['privacyStatus'],'private');self.assertTrue(meta['status']['containsSyntheticMedia']);self.assertEqual(result['id'],'abcdef123')
    def test_actual_ffmpeg_reformat(self):
        ffmpeg=shutil.which('ffmpeg')
        if not ffmpeg:
            try:import imageio_ffmpeg;ffmpeg=imageio_ffmpeg.get_ffmpeg_exe()
            except ImportError:self.skipTest('FFmpeg not installed')
        src=Path(self.temp.name)/'input.mp4'
        subprocess.run([ffmpeg,'-hide_banner','-loglevel','error','-y','-f','lavfi','-i','color=c=purple:s=96x64:r=8','-t','0.5','-c:v','libx264','-pix_fmt','yuv420p',str(src)],check=True)
        raw=src.read_bytes();asset=self.m.import_video(src.name,io.BytesIO(raw),len(raw))
        resized=self.m.reformat(asset,'vertical');target=self.m.asset_path(resized)
        self.assertNotEqual(asset,resized);self.assertEqual(src.read_bytes(),raw);self.assertGreater(target.stat().st_size,100)
        ffprobe=shutil.which('ffprobe')
        if ffprobe:
            result=json.loads(subprocess.check_output([ffprobe,'-v','error','-select_streams','v:0','-show_entries','stream=width,height','-of','json',str(target)]))
            self.assertEqual((result['streams'][0]['width'],result['streams'][0]['height']),(1080,1920))
    def test_http_token_and_state(self):
        shutil.copytree(Path(__file__).resolve().parent.parent/'web',self.s.root/'web')
        server=ThreadingHTTPServer(('127.0.0.1',0),Handler);server.studio=self.s;server.social=self.m
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        base=f'http://127.0.0.1:{server.server_port}'
        try:
            for route in ['/','/social.js','/social.css','/app.js','/style.css']:
                with urllib.request.urlopen(base+route) as resp:self.assertEqual(resp.status,200)
            with urllib.request.urlopen(base+'/api/social/state') as resp:d=json.load(resp)
            self.assertEqual(d['posts'],[]);self.assertIn('fbnc',d['brands'])
            body=json.dumps({'start':time.time()+5000}).encode()
            r=urllib.request.Request(base+'/api/social/weekly',data=body,headers={'Content-Type':'application/json','X-UGN-Token':'bad'})
            with self.assertRaises(urllib.error.HTTPError) as e:urllib.request.urlopen(r)
            self.assertEqual(e.exception.code,403)
            r=urllib.request.Request(base+'/api/social/weekly',data=body,headers={'Content-Type':'application/json','X-UGN-Token':self.s.token})
            with urllib.request.urlopen(r) as resp:self.assertEqual(len(json.load(resp)['posts']),7)
        finally:server.shutdown();server.server_close();thread.join()
if __name__=='__main__':unittest.main()
