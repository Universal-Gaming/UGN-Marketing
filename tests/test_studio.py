import json, tempfile, threading, time, unittest, urllib.request, urllib.error, uuid
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from models import graph, FILES
from studio import Studio, Handler, validate, encode_frames, ThreadingHTTPServer, DEFAULT_NEG, safe_reference
import base64, io

class StudioTests(unittest.TestCase):
    def test_validation_and_graph(self):
        j=validate({'prompt':'A purple nebula','seed':42})
        self.assertEqual((j['width'],j['height'],j['frames'],j['seed']),(384,224,17,42))
        g=graph(j)
        self.assertEqual(g['8']['class_type'],'EmptyHunyuanLatentVideo')
        self.assertEqual(g['9']['inputs']['seed'],42)
        self.assertEqual(g['12']['class_type'],'SaveImage')
        self.assertEqual(g['2']['inputs']['device'],'cpu')
        v=validate({'model':'vace','prompt':'A blue portal','frames':33})
        v['reference']='test.png'
        g=graph(v)
        self.assertEqual(g['8']['class_type'],'WanVaceToVideo')
        self.assertEqual(g['10']['inputs']['trim_amount'],['8',3])
        self.assertEqual(g['9']['inputs']['positive'],['8',0])
        for bad in ({'prompt':'x'},{'prompt':'good','frames':18},{'prompt':'good','steps':3},{'prompt':'good','preset':'480p','frames':81},{'prompt':'good','seed':'-1'},{'prompt':'good','model':'not-a-model'}):
            with self.assertRaises(ValueError):validate(bad)

    def test_safe_reference(self):
        with tempfile.TemporaryDirectory() as p:
            q=Path(p)/'reference.png'
            data=io.BytesIO();Image.new('RGB',(400,300),'purple').save(data,format='PNG')
            ref='data:image/png;base64,'+base64.b64encode(data.getvalue()).decode()
            self.assertEqual(safe_reference(ref,q),q.name)
            with Image.open(q) as img:self.assertEqual(img.size,(400,300))
            with self.assertRaises(ValueError):safe_reference('data:text/html;base64,YQ==',q)

    def test_preview_http_rejects_render(self):
        with tempfile.TemporaryDirectory() as p:
            root=Path(p)
            s=Studio(root,root/'comfy',False)
            server=ThreadingHTTPServer(('127.0.0.1',0),Handler);server.studio=s
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            base=f'http://127.0.0.1:{server.server_port}'
            try:
                with urllib.request.urlopen(base+'/api/status') as f:d=json.load(f)
                self.assertTrue(d['preview']);self.assertFalse(d['ready'])
                body=json.dumps({'prompt':'A nice video'}).encode()
                for token,code in [('wrong',403),(d['token'],400)]:
                    r=urllib.request.Request(base+'/api/jobs',data=body,headers={'Content-Type':'application/json','X-UGN-Token':token})
                    with self.assertRaises(urllib.error.HTTPError) as ctx:urllib.request.urlopen(r)
                    self.assertEqual(ctx.exception.code,code)
                with urllib.request.urlopen(base+'/api/jobs') as f:self.assertEqual(json.load(f)['jobs'],[])
            finally:s.stop=True;s.wake.set();server.shutdown();server.server_close();thread.join()

    def test_mock_engine_to_real_mp4(self):
        with tempfile.TemporaryDirectory() as p:
            root=Path(p);comfy=root/'comfy'
            for key in ['encoder','vae','t2v']:
                f=comfy/'models'/FILES[key][0];f.parent.mkdir(parents=True,exist_ok=True)
                with f.open('wb') as out:out.truncate(100_000_001) # sparse test placeholder, not a model
            seen={}
            def fake_req(path,payload=None,timeout=8):
                if path=='/system_stats':return {'devices':[]}
                if path=='/prompt':
                    g=payload['prompt'];prefix=g['12']['inputs']['filename_prefix'];folder=comfy/'output'/Path(prefix).parent
                    folder.mkdir(parents=True)
                    entries=[]
                    for i in range(17):
                        name=f'frame_{i:05d}.png';Image.new('RGB',(96,64),(i*10,30,120)).save(folder/name)
                        entries.append({'filename':name,'subfolder':folder.relative_to(comfy/'output').as_posix(),'type':'output'})
                    seen['output']={'12':{'images':entries}};seen['id']=payload['prompt_id'];return {'prompt_id':seen['id']}
                if path.startswith('/history/'):return {seen['id']:{'status':{'status_str':'success'},'outputs':seen['output']}}
                raise AssertionError(path)
            with patch('studio.req',side_effect=fake_req):
                s=Studio(root,comfy,True)
                try:
                    j=s.submit({'prompt':'Mock engine test','seed':1})
                    deadline=time.monotonic()+25
                    while time.monotonic()<deadline:
                        with s.lock: current=dict(s.jobs[0])
                        if current['status'] in ('complete','failed','cancelled'):break
                        time.sleep(.1)
                    self.assertEqual(current['status'],'complete',current.get('error'))
                    video=s.output/(j['id']+'.mp4')
                    self.assertGreater(video.stat().st_size,100)
                    self.assertEqual(current['actual_frames'],17)
                    self.assertTrue((s.output/(j['id']+'.png')).exists())
                    # Browser seeking via HTTP ranges.
                    server=ThreadingHTTPServer(('127.0.0.1',0),Handler);server.studio=s
                    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
                    try:
                        rq=urllib.request.Request(f'http://127.0.0.1:{server.server_port}'+current['video'],headers={'Range':'bytes=0-63'})
                        with urllib.request.urlopen(rq) as res:self.assertEqual((res.status,len(res.read())),(206,64))
                    finally:server.shutdown();server.server_close();thread.join()
                    self.assertEqual(json.loads(s.db.read_text())[0]['status'],'complete')
                finally:s.stop=True;s.wake.set();s.worker.join(2)

    def test_cancel_queued_and_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);s=Studio(root,root/'comfy',False)
            j=validate({'prompt':'Queued one'});s.jobs.append(j);s.save();s.cancel(j['id'])
            self.assertEqual(j['status'],'cancelled')
            interrupted=validate({'prompt':'Interrupted one'});interrupted['status']='running';s.jobs.append(interrupted);s.save()
            s.stop=True;s.wake.set();s.worker.join(2)
            s2=Studio(root,root/'comfy',False)
            try:self.assertEqual(s2.jobs[1]['status'],'failed')
            finally:s2.stop=True;s2.wake.set();s2.worker.join(2)
if __name__=='__main__':unittest.main()
