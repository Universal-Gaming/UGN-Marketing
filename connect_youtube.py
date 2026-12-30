"""Authorize one owned YouTube account through Google's desktop OAuth/PKCE flow."""
import base64, hashlib, json, secrets, time, urllib.parse, webbrowser
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from publishers import request, private_write, TOKEN_URL
from social import account_brand
from profiles import load_profiles
ROOT=Path(__file__).resolve().parent
SCOPE='https://www.googleapis.com/auth/youtube.upload'
def main():
    print('Use a Google Cloud OAuth Desktop app client with YouTube Data API v3 enabled.')
    brands=load_profiles(ROOT/'data')
    if not brands:raise ValueError('Create a community profile in UGN Marketing first.')
    keys=list(brands)
    for i,key in enumerate(keys,1):print(f'{i}. {brands[key]["name"]}')
    choice=int(input('Choose community number: '))
    if not 1<=choice<=len(keys):raise ValueError('Choose a listed community.')
    brand=keys[choice-1]
    path=input('Path to downloaded Desktop OAuth client JSON: ').strip().strip('"')
    src=json.loads(Path(path).read_text(encoding='utf-8-sig')).get('installed')
    if not src or not src.get('client_id'):raise ValueError('Choose an OAuth client JSON of type Desktop app.')
    state=secrets.token_urlsafe(32);verifier=secrets.token_urlsafe(64);challenge=base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
    response={}
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*a):pass
        def do_GET(self):
            p=urllib.parse.urlsplit(self.path);q=urllib.parse.parse_qs(p.query)
            if p.path!='/oauth' or q.get('state',[''])[0]!=state:
                self.send_error(400);return
            response.update({k:v[0] for k,v in q.items()})
            message=b'Authorization response received. Return to the UGN Marketing console.'
            self.send_response(200);self.send_header('Content-Type','text/plain');self.send_header('Content-Length',str(len(message)));self.end_headers();self.wfile.write(message)
    with HTTPServer(('127.0.0.1',0),Handler) as server:
        redirect=f'http://127.0.0.1:{server.server_port}/oauth'
        params={'client_id':src['client_id'],'redirect_uri':redirect,'response_type':'code','scope':SCOPE,'state':state,'code_challenge':challenge,'code_challenge_method':'S256','access_type':'offline','prompt':'consent select_account'}
        url='https://accounts.google.com/o/oauth2/v2/auth?'+urllib.parse.urlencode(params)
        print('Select the intended YouTube account and authorize the upload scope in your browser.')
        webbrowser.open(url)
        server.timeout=1;deadline=time.monotonic()+300
        while not response and time.monotonic()<deadline:server.handle_request()
    if not response.get('code'):raise RuntimeError('No authorization code received; consent cancelled or timed out.')
    params={'client_id':src['client_id'],'client_secret':src.get('client_secret',''),'code':response['code'],'redirect_uri':redirect,'code_verifier':verifier,'grant_type':'authorization_code'}
    token,_=request(TOKEN_URL,'POST',urllib.parse.urlencode(params).encode(),{'Content-Type':'application/x-www-form-urlencoded'})
    if not token.get('refresh_token'):raise RuntimeError('No refresh token received. Revoke access and reconnect if necessary.')
    private_write(ROOT/'data'/'private'/f'youtube-{account_brand(brand)}.json',{'client_id':src['client_id'],'client_secret':src.get('client_secret',''),'refresh_token':token['refresh_token']})
    print('Authorized. Refresh Connections in the manager. Test a private upload before public scheduling.')
if __name__=='__main__':
    try:main()
    except Exception as e:print('Connection failed:',e);raise SystemExit(1)
