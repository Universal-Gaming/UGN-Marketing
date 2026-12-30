import json, socket,tempfile,threading,unittest,urllib.error,urllib.request
from pathlib import Path
from unittest.mock import patch
from marketing import Marketing,analyze_html,fetch_page,public_ip,safe_url,tracking_url,csv_rows,summary
from studio import Studio,Handler,ThreadingHTTPServer
HTML='''<!doctype html><html lang="en"><head><title>Example Gaming</title><meta name="description" content="Join our community."><meta name="viewport" content="width=device-width"><meta property="og:title" content="Example"><meta property="og:image" content="/cover.png"><link rel="canonical" href="https://example.com/"></head><body><h1>Example Gaming</h1><img alt="A castle" src="/castle.png"><a href="/join">Join</a></body></html>'''
ROW={'date':'2026-12-30','platform':'discord','campaign':'Launch','impressions':100,'clicks':7,'engagements':10,'conversions':2}
class MarketingTests(unittest.TestCase):
 def test_audit_parser(self):
    result=analyze_html('https://example.com/',HTML)
    self.assertEqual(result['score'],100)
    self.assertEqual(result['links'],1)
    bad=analyze_html('http://example.com/','<meta name="robots" content="noindex"><img src=x>')
    self.assertLess(bad['score'],50)
    self.assertFalse(next(c for c in bad['checks'] if c['name']=='Robots meta')['pass'])
 def test_url_safety(self):
    for url in ['file:///tmp/test','http://u:p@example.com/','http://example.com:8080','https://example.com/\n']:
        with self.assertRaises(ValueError):safe_url(url)
    with patch('marketing.socket.getaddrinfo',return_value=[(socket.AF_INET,socket.SOCK_STREAM,6,'',('127.0.0.1',80))]):
        with self.assertRaises(ValueError):public_ip('localhost',80)
    with patch('marketing.socket.getaddrinfo',return_value=[(socket.AF_INET,socket.SOCK_STREAM,6,'',('8.8.8.8',443))]):
        self.assertEqual(public_ip('example.com',443),'8.8.8.8')
 def test_utm(self):
    url=tracking_url('https://example.com/path?a=1&utm_source=old#section','discord','social','winter launch','')
    self.assertIn('a=1&utm_source=discord&utm_medium=social&utm_campaign=winter+launch',url)
    self.assertTrue(url.endswith('#section'))
    self.assertNotIn('old',url)
 def test_persistence_isolation_and_updates(self):
    with tempfile.TemporaryDirectory() as d:
        a=Marketing(d);self.assertEqual(a.snapshot()['metrics'],[])
        a.record([ROW]);a.record([dict(ROW,clicks=8)]);self.assertEqual(len(a.snapshot()['metrics']),1)
        self.assertEqual(summary(a.snapshot()['metrics'])['ctr'],8)
        with patch('marketing.fetch_page',return_value=('https://example.com/',HTML,len(HTML))):
            a.run_audit('https://example.com/')
        a.link(dict(url='https://example.com/',source='discord',medium='social',campaign='launch'))
        a.design({'graphicFormat':'square','graphicTheme':'cosmic','graphicTitle':'Launch'})
        b=Marketing(d);self.assertEqual(b.snapshot()['metrics'][0]['clicks'],8)
        self.assertEqual(b.snapshot()['audits'][0]['score'],100)
        self.assertEqual(b.snapshot()['design']['graphicTitle'],'Launch')
        b.remove(ROW);self.assertEqual(b.snapshot()['metrics'],[])
        with tempfile.TemporaryDirectory() as other:self.assertEqual(Marketing(other).snapshot()['audits'],[])
 def test_csv_validation(self):
    text='date,platform,campaign,impressions,clicks,engagements,conversions\n2026-12-30,discord,Launch,100,7,10,2\n'
    self.assertEqual(csv_rows(text),[ROW])
    for bad in ['date,name\n1,foo',text.replace(',100,',',-100,'),text.replace(',discord,',',invalid,')]:
        with self.assertRaises(ValueError):csv_rows(bad)
 def test_http_local_auth(self):
    with tempfile.TemporaryDirectory() as d:
        root=Path(d);s=Studio(root,root/'comfy',False);server=ThreadingHTTPServer(('127.0.0.1',0),Handler);server.studio=s;server.marketing=Marketing(s.data)
        th=threading.Thread(target=server.serve_forever,daemon=True);th.start();base=f'http://127.0.0.1:{server.server_port}'
        try:
            def call(token):
                return urllib.request.urlopen(urllib.request.Request(base+'/api/marketing/metric',json.dumps(ROW).encode(),{'Content-Type':'application/json','X-UGN-Token':token}))
            with self.assertRaises(urllib.error.HTTPError) as err:call('bad')
            self.assertEqual(err.exception.code,403)
            with call(s.token) as r: self.assertEqual(json.load(r)['metrics'],[ROW])
            with urllib.request.urlopen(base+'/api/marketing/state') as r:self.assertEqual(json.load(r)['metrics'],[ROW])
        finally:s.stop=True;s.wake.set();server.shutdown();server.server_close();th.join()
