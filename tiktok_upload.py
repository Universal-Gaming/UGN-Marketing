"""TikTok Content Posting API inbox draft transfers, never direct posting."""
import json,re,time,urllib.parse,urllib.request,urllib.error
from publishers import request,token_headers,OPENER,PublishRejected,PublishUncertain,MAX_VIDEO
BASE='https://open.tiktokapis.com/v2/'
MAX_CHUNK=50_000_000

def api(token,path,body=None):
    headers=token_headers(token);headers['Content-Type']='application/json; charset=UTF-8'
    d,_=request(BASE+path,'GET' if body is None else 'POST',None if body is None else json.dumps(body).encode(),headers,timeout=40)
    if not isinstance(d,dict) or (d.get('error') or {}).get('code')!='ok' or not isinstance(d.get('data'),dict):raise PublishRejected('TikTok API rejected the request. Verify app approval, token scopes, limits and media.')
    return d['data']

def credentials(token):
    u=api(token,'user/info/?fields=open_id,display_name').get('user') or {}
    uid=u.get('open_id');name=u.get('display_name')
    if not isinstance(uid,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}',uid) or not isinstance(name,str) or not name.strip():raise PublishRejected('Could not verify TikTok account identity.')
    return {'id':uid,'name':name[:150],'token':token}

def chunks(size):
    if type(size)!=int or not 12<=size<=MAX_VIDEO:raise ValueError('Choose an MP4 under 100 MiB.')
    if size<=64_000_000:return size,[(0,size)]
    chunk=MAX_CHUNK if size>=2*MAX_CHUNK else size//2
    count=size//chunk
    return chunk,[(i*chunk,size if i==count-1 else (i+1)*chunk) for i in range(count)]

def upload_url(value):
    if not isinstance(value,str) or len(value)>4096:raise PublishRejected('TikTok did not provide a valid upload URL.')
    p=urllib.parse.urlsplit(value)
    if p.scheme!='https' or p.netloc!='open-upload.tiktokapis.com' or p.path!='/video/' or not p.query or p.fragment:raise PublishRejected('Unexpected TikTok upload destination. No video was sent.')
    return value

def put(url,chunk,start,end,total):
    req=urllib.request.Request(upload_url(url),data=chunk,method='PUT',headers={'Content-Type':'video/mp4','Content-Length':str(len(chunk)),'Content-Range':f'bytes {start}-{end-1}/{total}'})
    try:
        with OPENER.open(req,timeout=180) as r:
            if r.status!=(201 if end==total else 206):raise PublishUncertain('TikTok did not confirm the expected video chunk. Check the inbox before trying again.')
    except (OSError,urllib.error.URLError,ValueError):raise PublishUncertain('TikTok video transfer was interrupted. Check the inbox before trying again.') from None

def inbox(config,media):
    if not media or not media.is_file():raise PublishRejected('Choose a saved MP4 first.')
    size=media.stat().st_size;chunk,ranges=chunks(size)
    with media.open('rb') as f:
        if f.read(12)[4:8]!=b'ftyp':raise PublishRejected('Expected a standard MP4.')
        f.seek(0)
        actual=credentials(config['token'])
        if actual['id']!=config['id']:raise PublishRejected('TikTok account changed. Reconnect before uploading.')
        d=api(config['token'],'post/publish/inbox/video/init/',{'source_info':{'source':'FILE_UPLOAD','video_size':size,'chunk_size':chunk,'total_chunk_count':len(ranges)}})
        pid=d.get('publish_id')
        if not isinstance(pid,str) or not re.fullmatch(r'[A-Za-z0-9_.~-]{1,200}',pid):raise PublishRejected('TikTok did not return an upload ID.')
        url=upload_url(d.get('upload_url'))
        for start,end in ranges:
            b=f.read(end-start)
            if len(b)!=end-start:raise PublishUncertain('Video changed during upload. Check the TikTok inbox.')
            put(url,b,start,end,size)
    try:
        for i in range(6):
            d=api(config['token'],'post/publish/status/fetch/',{'publish_id':pid})
            if d.get('status') in ('SEND_TO_USER_INBOX','PUBLISH_COMPLETE'):
                return {'id':pid,'url':'','detail':'TikTok inbox transfer confirmed. Finish editing, disclosure and posting in TikTok.'}
            if d.get('status')=='FAILED':raise PublishRejected('TikTok reports the draft transfer failed.')
            if i<5:time.sleep(10)
    except PublishRejected:raise PublishUncertain('TikTok accepted the file but inbox delivery is not confirmed. Check your account.') from None
    raise PublishUncertain('TikTok is still processing. Check your inbox before attempting another transfer.')
