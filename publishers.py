"""Official API clients. No scraping, login automation, or paid providers."""
import base64, hashlib, json, re, secrets, urllib.request, urllib.parse, urllib.error, os
from pathlib import Path

class PublishRejected(Exception):
    """No confirmed publication; user must review before retrying."""
class PublishUncertain(Exception):
    """Request may have posted; do not automatically retry."""
MAX_DISCORD=8*1024*1024
MAX_VIDEO=100*1024*1024
TOKEN_URL='https://oauth2.googleapis.com/token'
UPLOAD_URL='https://www.googleapis.com/upload/youtube/v3/videos?part=snippet,status&uploadType=resumable'

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None
OPENER=urllib.request.build_opener(NoRedirect())

def request(url, method='GET', data=None, headers=None, timeout=45, publish=False):
    # HTTP errors are intentionally sanitized; webhook tokens must never enter logs.
    r=urllib.request.Request(url,data=data,headers=headers or {},method=method)
    try:
        with OPENER.open(r,timeout=timeout) as resp:
            raw=resp.read(1024*1024)
            return (json.loads(raw) if raw else {},dict(resp.headers))
    except urllib.error.HTTPError as e:
        if publish and (e.code>=500 or e.code in (408,429)):
            raise PublishUncertain(f'Provider returned HTTP {e.code}. Check your account before retrying.') from None
        raise PublishRejected(f'Provider returned HTTP {e.code}. Verify account, permissions, rate limits and content.') from None
    except (OSError,ValueError,urllib.error.URLError):
        if publish: raise PublishUncertain('Connection or response interrupted. Check your account before retrying.') from None
        raise PublishRejected('Provider connection failed. Check network and credentials.') from None

def check_webhook(url):
    if not isinstance(url,str): raise ValueError('Enter an official Discord webhook URL.')
    p=urllib.parse.urlsplit(url)
    if p.scheme!='https' or p.netloc not in ('discord.com','discordapp.com') or p.query or p.fragment or not re.fullmatch(r'/api(?:/v\d+)?/webhooks/\d+/[A-Za-z0-9_-]+',p.path):
        raise ValueError('Use the exact HTTPS Discord webhook URL from channel integrations.')
    return url

def discord_publish(webhook,caption,media):
    url=check_webhook(webhook)+'?wait=true'
    if not 0<len(caption)<=2000: raise PublishRejected('Discord caption must contain 1–2000 characters.')
    payload={'content':caption,'allowed_mentions':{'parse':[]}}
    headers={}
    if media:
        if media.stat().st_size>MAX_DISCORD: raise PublishRejected('Video exceeds this app’s conservative 8 MiB Discord attachment limit. Export and upload manually, or compress.')
        boundary='ugn'+secrets.token_hex(16)
        head=(f'--{boundary}\r\nContent-Disposition: form-data; name="payload_json"\r\nContent-Type: application/json\r\n\r\n'+json.dumps(payload)+f'\r\n--{boundary}\r\nContent-Disposition: form-data; name="files[0]"; filename="UGN-video.mp4"\r\nContent-Type: video/mp4\r\n\r\n').encode()
        body=head+media.read_bytes()+f'\r\n--{boundary}--\r\n'.encode()
        headers['Content-Type']='multipart/form-data; boundary='+boundary
    else:
        body=json.dumps(payload).encode();headers['Content-Type']='application/json'
    result,_=request(url,'POST',body,headers,publish=True)
    if not result.get('id'): raise PublishUncertain('Discord did not return a message ID. Check the channel before retrying.')
    message=str(result['id']);channel=str(result.get('channel_id',''))
    guild=str(result.get('guild_id',''))
    message_url=f'https://discord.com/channels/{guild}/{channel}/{message}' if guild.isdigit() and channel.isdigit() and message.isdigit() else ''
    return {'id':message,'url':message_url,'detail':'Discord message confirmed'}

def private_write(path,data):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    try:os.chmod(path.parent,0o700)
    except OSError:pass
    tmp=path.with_suffix('.tmp')
    with open(tmp,'w',encoding='utf-8') as f:
        try:os.chmod(tmp,0o600)
        except OSError:pass
        json.dump(data,f,indent=2)
    tmp.replace(path)

def refresh_google(token):
    params={'client_id':token['client_id'],'client_secret':token.get('client_secret',''),'refresh_token':token['refresh_token'],'grant_type':'refresh_token'}
    d,_=request(TOKEN_URL,'POST',urllib.parse.urlencode(params).encode(),{'Content-Type':'application/x-www-form-urlencoded'})
    if not d.get('access_token'):raise PublishRejected('YouTube authorization expired. Reconnect your Google account.')
    return d['access_token']

def youtube_publish(config,post,caption,media):
    if not media or not media.is_file():raise PublishRejected('YouTube upload requires a video asset.')
    if media.stat().st_size>MAX_VIDEO:raise PublishRejected('Video exceeds this app’s 100 MiB upload limit; upload manually.')
    if len(post['title'])>100 or len(caption.encode('utf-8'))>5000 or any(c in post['title']+caption for c in '<>'):raise PublishRejected('YouTube title or description is invalid.')
    token=refresh_google(config)
    metadata={'snippet':{'title':post['title'],'description':caption,'categoryId':'20'},'status':{'privacyStatus':post['privacy'],'selfDeclaredMadeForKids':post['made_for_kids'],'containsSyntheticMedia':post['synthetic']}}
    size=media.stat().st_size
    _,headers=request(UPLOAD_URL,'POST',json.dumps(metadata).encode(),{'Authorization':'Bearer '+token,'Content-Type':'application/json; charset=UTF-8','X-Upload-Content-Length':str(size),'X-Upload-Content-Type':'video/mp4'},timeout=60)
    location=next((v for k,v in headers.items() if k.lower()=='location'),None)
    if not location:raise PublishRejected('YouTube did not return an upload session.')
    p=urllib.parse.urlsplit(location)
    if p.scheme!='https' or not p.hostname or not (p.hostname=='googleapis.com' or p.hostname.endswith('.googleapis.com')) or p.username or p.password:
        raise PublishRejected('Unexpected YouTube upload destination.')
    result,_=request(location,'PUT',media.read_bytes(),{'Authorization':'Bearer '+token,'Content-Type':'video/mp4','Content-Length':str(size)},timeout=300,publish=True)
    vid=str(result.get('id',''))
    if not re.fullmatch(r'[A-Za-z0-9_-]{5,32}',vid):raise PublishUncertain('YouTube did not return a valid video ID. Check Studio before retrying.')
    return {'id':vid,'url':'https://www.youtube.com/watch?v='+vid,'detail':'YouTube upload confirmed; processing may still be pending'}
