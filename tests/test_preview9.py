import hashlib,io,json,os,tempfile,time,unittest,urllib.parse,zipfile
from pathlib import Path
from unittest.mock import patch
from publishers import mastodon_credentials,mastodon_publish,threads_credentials,threads_publish,PublishRejected,PublishUncertain
from social import SocialManager,template,caption_for
from studio import Studio
from fixtures import BRANDS
from profiles import save_profiles
import dependencies
TOKEN='exampleToken'+'A'*30
MAST={'id':'123','username':'example','host':'mastodon.social','token':TOKEN}
THREAD={'id':'456','username':'example','token':TOKEN}
def resp(d):return (d,{})
class Preview9Tests(unittest.TestCase):
 def test_mastodon_identity_public_status(self):
    with patch('publishers.request',side_effect=[resp({'id':'123','username':'example'}),resp({'id':'777','account':{'id':'123'}})]) as req:
        receipt=mastodon_publish(MAST,'Hello',None)
        self.assertEqual(receipt['url'],'https://mastodon.social/@example/777')
        self.assertEqual(urllib.parse.parse_qs(req.call_args.args[2].decode())['visibility'],['public'])
        self.assertTrue(req.call_args.kwargs['publish'])
    with patch('publishers.request') as req:
        with self.assertRaises(ValueError):mastodon_credentials('localhost',TOKEN)
        req.assert_not_called()
 def test_threads_two_step_and_uncertain(self):
    with patch('publishers.request',side_effect=[resp({'id':'456','username':'example'}),resp({'id':'789'}),resp({'id':'999'})]) as req:
        self.assertEqual(threads_publish(THREAD,'Hello',None)['id'],'999')
        self.assertTrue(req.call_args_list[1].args[0].endswith('/456/threads'))
        self.assertTrue(req.call_args_list[2].args[0].endswith('/456/threads_publish'))
        self.assertTrue(req.call_args.kwargs['publish'])
        self.assertNotIn(TOKEN,req.call_args.args[0])
    with patch('publishers.request',side_effect=[resp({'id':'456','username':'example'}),resp({'id':'789'}),resp({})]):
        with self.assertRaises(PublishUncertain):threads_publish(THREAD,'Hello',None)
 def test_text_connections_schedule_and_secrecy(self):
    with tempfile.TemporaryDirectory() as d:
        root=Path(d);s=Studio(root,root/'comfy',False);save_profiles(s.data,BRANDS);m=SocialManager(s,False)
        try:
            with patch('social.mastodon_credentials',return_value=MAST),patch('social.threads_credentials',return_value=THREAD):
                m.connect_text_social('ugn','mastodon',{'host':'mastodon.social','token':TOKEN});m.connect_text_social('ugn','threads',{'token':TOKEN})
            sshot=m.snapshot();self.assertNotIn(TOKEN,json.dumps(sshot));self.assertIn('@example@mastodon.social',sshot['text_destinations']['ugn']['mastodon'])
            p=template('ugn','Hello',BRANDS);p.update(due=time.time()+5,targets=[{'platform':'mastodon','mode':'auto'},{'platform':'threads','mode':'auto'}]);p=m.save_draft(p);m.schedule(p['id'],True)
            with patch('social.mastodon_publish',return_value={'id':'1','url':'','detail':'Confirmed'}) as a,patch('social.threads_publish',return_value={'id':'2','url':'','detail':'Confirmed'}) as b:
                for i in range(4):m.tick(p['due']+i+1)
                a.assert_called_once();b.assert_called_once()
            self.assertTrue(all(t['status']=='published' for t in m.get(p['id'])['targets']))
            p.update(id=None,render=True,prompt='original scene');p=m.save_draft(p)
            with self.assertRaises(ValueError):m.schedule(p['id'],True)
            self.assertEqual(len(caption_for('ugn','x'*1800,'mastodon',BRANDS)),500)
        finally:s.stop=True;s.wake.set();s.worker.join(2)
 def test_wheel_checksum_and_safe_extraction(self):
    with tempfile.TemporaryDirectory() as d:
        root=Path(d);wheel=root/'fixture.whl'
        with zipfile.ZipFile(wheel,'w') as z:
            z.writestr('imageio_ffmpeg/binaries/ffmpeg-win-x86_64.exe',b'fixture')
            z.writestr('../../bad.exe',b'bad');z.writestr('imageio_ffmpeg-0.7.0.dist-info/LICENSE',b'notice')
        with self.assertRaises(ValueError):dependencies.extract_verified(wheel,root)
        with patch('dependencies.DIGEST',hashlib.sha256(wheel.read_bytes()).hexdigest()),patch('dependencies.subprocess.run') as run:
            out=dependencies.extract_verified(wheel,root)
            self.assertEqual(out.read_bytes(),b'fixture');self.assertEqual(run.call_count,2)
            self.assertEqual(len(list(root.glob('notice-*'))),1)
        self.assertFalse((root/'bad.exe').exists())
 def test_portable_preferred_and_confirmation(self):
    with tempfile.TemporaryDirectory() as d:
        root=Path(d);p=dependencies.portable_ffmpeg(root);p.parent.mkdir();p.write_bytes(b'fixture')
        self.assertEqual(dependencies.ffmpeg_path(root),str(p))
        with self.assertRaises(ValueError):dependencies.start(False)
