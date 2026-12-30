import json,tempfile,time,unittest
from pathlib import Path
from studio import Studio
from social import SocialManager,template
from unittest.mock import patch
from writing import local_copy
class ProfileTests(unittest.TestCase):
    def test_fresh_isolation_and_reopen(self):
        with tempfile.TemporaryDirectory() as root:
            a=Path(root)/'a'; b=Path(root)/'b';a.mkdir();b.mkdir()
            studios=[Studio(p,p/'engine',False) for p in (a,b)]
            try:
                m,n=[SocialManager(s,False) for s in studios]
                self.assertEqual(m.snapshot()['brands'],{})
                self.assertEqual(m.posts,[])
                k=m.add_profile({'name':'Test Guild','starter':'A creative community.','site':'https://example.org/'})
                j=m.add_profile({'name':'Other Guild','starter':'Independent group.'})
                self.assertNotEqual(k,j)
                m.connect_discord(k,'https://discord.com/api/webhooks/123456/testtoken')
                self.assertFalse(m.connections()[j]['discord'])
                plan=m.weekly(time.time()+3600,k)
                self.assertEqual(len(plan),7)
                self.assertTrue(all(p['brand']==k and p['targets'][0]['status']=='draft' for p in plan))
                self.assertNotIn('Community: ',plan[0]['caption'])
                reopened=SocialManager(studios[0],False)
                self.assertEqual(reopened.brands[k]['name'],'Test Guild')
                self.assertEqual(len(reopened.posts),7)
                self.assertEqual(n.snapshot()['brands'],{})
                self.assertEqual(n.posts,[])
                self.assertEqual(n.connections(),{})
                with self.assertRaises(ValueError):m.add_profile({'name':'Test','starter':'test','site':'javascript:alert(1)'})
                m.schedule(plan[0]['id'],True)
                with self.assertRaises(ValueError):m.update_profile(k,{'name':'New','starter':'New'})
            finally:
                for s in studios:s.stop=True;s.wake.set();s.worker.join(2)
    def test_ollama_local_request(self):
        class Response:
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def __init__(self,data):self.data=data
            def read(self,*args):return json.dumps(self.data).encode()
        with patch('urllib.request.build_opener') as op:
            op.return_value.open.side_effect=[Response({'models':[{'name':'local:3b','size':100000001}]}),Response({'response':json.dumps({'title':'Test','caption':'Caption','prompt':'Scene'})})]
            result=local_copy({'name':'Example'},'launch','local:3b')
            self.assertEqual(result['title'],'Test')
            self.assertEqual(op.return_value.open.call_args.args[0].full_url,'http://127.0.0.1:11434/api/generate')
        with self.assertRaises(ValueError):local_copy({},'topic','http://example.com')
