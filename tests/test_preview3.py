import json,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from publishers import bluesky_publish,bluesky_credentials,bluesky_stats,youtube_stats,link_facets,PublishRejected,PublishUncertain
from social import SocialManager,template
from studio import Studio
from images import validate_image,image_graph
from marketing import Marketing
from fixtures import BRANDS
from profiles import save_profiles

DID='did:plc:abcdefghijklmnopqrstuvwx'
URI='at://'+DID+'/app.bsky.feed.post/3abc123'
SESSION={'did':DID,'accessJwt':'test-token'}
CFG={'handle':'example.bsky.social','app_password':'aaaa-bbbb-cccc-dddd','did':DID}

class Preview3Tests(unittest.TestCase):
 def test_bluesky_auth_record_and_links(self):
    self.assertEqual(bluesky_credentials('Example.bsky.social','aaaa-bbbb-cccc-dddd')['handle'],'example.bsky.social')
    with self.assertRaises(ValueError):bluesky_credentials('example.bsky.social','main-password')
    with patch('publishers.request',side_effect=[(SESSION,{}),({'uri':URI},{})]) as req:
        receipt=bluesky_publish(CFG,'🚀 Visit https://example.org/',None)
        self.assertEqual(receipt['id'],URI)
        record=json.loads(req.call_args.args[2])['record']
        self.assertEqual(record['facets'][0]['index']['byteStart'],len('🚀 Visit '.encode()))
        self.assertEqual(record['$type'],'app.bsky.feed.post')
        self.assertTrue(req.call_args.kwargs['publish'])
    with patch('publishers.request',return_value=({'did':'did:plc:zzzzzzzzzzzzzzzzzzzzzzzz','accessJwt':'x'},{})):
        with self.assertRaises(PublishRejected):bluesky_publish(CFG,'Hi',None)
    with patch('publishers.request',side_effect=[(SESSION,{}),({}, {})]):
        with self.assertRaises(PublishUncertain):bluesky_publish(CFG,'Hi',None)
 def test_bluesky_scheduler_and_account_secret(self):
    with tempfile.TemporaryDirectory() as d:
        root=Path(d);s=Studio(root,root/'comfy',False);save_profiles(s.data,BRANDS);m=SocialManager(s,False)
        try:
            with patch('social.bluesky_session',return_value=SESSION):m.connect_bluesky('fbnc',CFG['handle'],CFG['app_password'])
            self.assertTrue(m.connections()['fbnc']['bluesky'])
            self.assertNotIn(CFG['app_password'],json.dumps(m.snapshot()))
            def draft(**kw):
                p=template('fbnc','News',BRANDS);p.update(due=time.time()+5,targets=[{'platform':'bluesky','mode':'auto'}],**kw);return m.save_draft(p)
            bad=draft(render=True)
            with self.assertRaises(ValueError):m.schedule(bad['id'],True)
            p=draft();m.schedule(p['id'],True)
            with patch('social.bluesky_publish',return_value={'id':URI,'detail':'Confirmed','url':'https://bsky.app'} ) as pub:m.tick(p['due']+1);m.tick(p['due']+2);pub.assert_called_once()
            self.assertEqual(m.get(p['id'])['targets'][0]['status'],'published')
        finally:s.stop=True;s.wake.set();s.worker.join(2)
 def test_public_post_counts_and_snapshot_secret(self):
    yt={'items':[{'id':'abcdefghijk','statistics':{'viewCount':'123','likeCount':'4'}}]}
    with patch('publishers.request',return_value=(yt,{})):
        result=youtube_stats('https://www.youtube.com/watch?v=abcdefghijk','A'*30)
    self.assertEqual(result['counts'],{'Views':123,'Likes':4,'Comments':None})
    with patch('publishers.request',return_value=({'posts':[{'uri':URI,'likeCount':8,'repostCount':2}]},{})):
        b=bluesky_stats(URI)
    self.assertEqual(b['counts'],{'Likes':8,'Replies':None,'Reposts':2,'Quotes':None})
    with tempfile.TemporaryDirectory() as d:
        m=Marketing(d)
        with patch('publishers.youtube_stats',return_value=result):m.public_stats({'platform':'youtube','url':'abcdefghijk','label':'Launch','key':'A'*30,'remember':True})
        snap=m.snapshot();self.assertTrue(snap['youtube_stats_key_saved']);self.assertNotIn('A'*30,json.dumps(snap))
        self.assertEqual(snap['public_stats'][0]['counts']['Views'],123);self.assertEqual(snap['metrics'],[])
        m.forget_stats_key();self.assertFalse(m.snapshot()['youtube_stats_key_saved'])
 def test_image_graph_and_validation(self):
    with tempfile.TemporaryDirectory() as d:
        root=Path(d);ck=root/'models/checkpoints';ck.mkdir(parents=True);(ck/'demo.safetensors').write_bytes(b'fixture')
        j=validate_image({'checkpoint':'demo.safetensors','prompt':'Original landscape','seed':1,'aspect':'wide'},root)
        g=image_graph(j);self.assertEqual(g['1']['inputs']['ckpt_name'],'demo.safetensors');self.assertEqual(g['8']['inputs']['width'],896)
        with self.assertRaises(ValueError):validate_image({'checkpoint':'../demo.safetensors','prompt':'Original landscape'},root)
 def test_image_worker_to_real_png_mock_engine(self):
    with tempfile.TemporaryDirectory() as d:
        root=Path(d);comfy=root/'comfy';ck=comfy/'models/checkpoints';ck.mkdir(parents=True);(ck/'demo.safetensors').write_bytes(b'fixture')
        seen={}
        def fake(path,payload=None,timeout=8):
            if path=='/system_stats':return {'devices':[]}
            if path=='/prompt':
                prefix=payload['prompt']['12']['inputs']['filename_prefix'];folder=comfy/'output'/Path(prefix).parent;folder.mkdir(parents=True)
                name='image_0001.png';Image.new('RGB',(512,512),'purple').save(folder/name)
                seen['item']={'filename':name,'subfolder':folder.relative_to(comfy/'output').as_posix(),'type':'output'}
                return {'prompt_id':payload['prompt_id']}
            if path.startswith('/history/'):return {path.split('/')[-1]:{'status':{'status_str':'success'},'outputs':{'12':{'images':[seen['item']]}}}}
            raise AssertionError(path)
        with patch('studio.req',side_effect=fake):
            s=Studio(root,comfy,True)
            try:
                j=s.submit_image({'checkpoint':'demo.safetensors','prompt':'Purple cosmos','aspect':'small','seed':2})
                deadline=time.monotonic()+15
                while time.monotonic()<deadline:
                    with s.lock:actual=dict(s.jobs[0])
                    if actual['status'] in ('complete','failed'):break
                    time.sleep(.1)
                self.assertEqual(actual['status'],'complete',actual)
                with Image.open(s.output/(j['id']+'.png')) as im:self.assertEqual(im.size,(512,512))
                self.assertFalse((s.output/(j['id']+'.mp4')).exists())
            finally:s.stop=True;s.wake.set();s.worker.join(3)
