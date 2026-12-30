"""Official API clients. No scraping, login automation, or paid providers."""
import base64, hashlib, json, re, secrets, urllib.request, urllib.parse, urllib.error, os
from pathlib import Path
from credentials import private_write,private_read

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

# Bluesky-hosted accounts only. App passwords are revocable and never returned by UI.
BSKY='https://bsky.social/xrpc/'
BSKY_PUBLIC='https://public.api.bsky.app/xrpc/'
DID=re.compile(r'did:(?:plc:[a-z2-7]{24}|web:[A-Za-z0-9._:%-]{1,200})\Z')
RKEY=re.compile(r'[A-Za-z0-9._~:-]{1,128}\Z')
HANDLE=re.compile(r'[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?\Z')

def bluesky_credentials(handle,password):
    if not isinstance(handle,str) or not HANDLE.fullmatch(handle) or '.' not in handle:raise ValueError('Enter a Bluesky handle without @.')
    if not isinstance(password,str) or not re.fullmatch(r'[a-zA-Z0-9]{4}(?:-[a-zA-Z0-9]{4}){3}',password):raise ValueError('Use a revocable Bluesky app password, not your account password.')
    return {'handle':handle.lower(),'app_password':password}

def bluesky_session(config):
    data,_=request(BSKY+'com.atproto.server.createSession','POST',json.dumps({'identifier':config['handle'],'password':config['app_password']}).encode(),{'Content-Type':'application/json'})
    if not isinstance(data.get('did'),str) or not DID.fullmatch(data['did']) or not isinstance(data.get('accessJwt'),str) or not data['accessJwt']:
        raise PublishRejected('Bluesky did not return a valid session.')
    return data

def link_facets(text):
    facets=[]
    for m in re.finditer(r'https?://[^\s<>"]+',text):
        uri=m.group().rstrip('.,!?;:)]}')
        p=urllib.parse.urlsplit(uri)
        if not p.hostname or p.username or p.password:continue
        start=len(text[:m.start()].encode('utf-8'))
        facets.append({'index':{'byteStart':start,'byteEnd':start+len(uri.encode('utf-8'))},'features':[{'$type':'app.bsky.richtext.facet#link','uri':uri}]})
    return facets

def bluesky_publish(config,caption,media):
    import datetime as dt
    if media:raise PublishRejected('Bluesky automatic publishing is text and links only in this preview. Export media for manual posting.')
    if not caption or len(caption)>300 or len(caption.encode('utf-8'))>3000:raise PublishRejected('Bluesky text exceeds this preview’s 300-character safety limit.')
    session=bluesky_session(config);did=session['did']
    if did!=config.get('did'):raise PublishRejected('Bluesky account identity changed. Reconnect and review the schedule.')
    record={'$type':'app.bsky.feed.post','text':caption,'createdAt':dt.datetime.now(dt.timezone.utc).isoformat(timespec='milliseconds').replace('+00:00','Z')}
    facets=link_facets(caption)
    if facets:record['facets']=facets
    result,_=request(BSKY+'com.atproto.repo.createRecord','POST',json.dumps({'repo':did,'collection':'app.bsky.feed.post','record':record}).encode(),{'Content-Type':'application/json','Authorization':'Bearer '+session['accessJwt']},publish=True)
    uri=result.get('uri','');prefix=f'at://{did}/app.bsky.feed.post/'
    rkey=uri[len(prefix):] if isinstance(uri,str) and uri.startswith(prefix) else ''
    if not RKEY.fullmatch(rkey):raise PublishUncertain('Bluesky did not return a valid post URI. Check your profile before retrying.')
    return {'id':uri,'url':f'https://bsky.app/profile/{did}/post/{rkey}','detail':'Bluesky post confirmed'}

def youtube_id(value):
    if not isinstance(value,str) or len(value)>2048:raise ValueError('Enter a YouTube video URL or ID.')
    if re.fullmatch(r'[A-Za-z0-9_-]{11}',value):return value
    p=urllib.parse.urlsplit(value);video=''
    if p.scheme=='https' and not p.username and not p.password and p.port in (None,443):
        if p.hostname=='youtu.be':video=p.path.strip('/')
        elif p.hostname in ('www.youtube.com','youtube.com','m.youtube.com'):
            if p.path=='/watch':video=urllib.parse.parse_qs(p.query).get('v',[''])[0]
            elif p.path.startswith(('/shorts/','/live/','/embed/')):video=p.path.split('/')[2]
    if not re.fullmatch(r'[A-Za-z0-9_-]{11}',video):raise ValueError('Enter a valid public YouTube video URL or ID.')
    return video

def count(value):
    if type(value)==int and value>=0:return value
    if isinstance(value,str) and re.fullmatch(r'[0-9]{1,20}',value):return int(value)
    return None

def youtube_stats(value,key):
    vid=youtube_id(value)
    if not isinstance(key,str) or not re.fullmatch(r'[A-Za-z0-9_-]{20,100}',key):raise ValueError('Enter a YouTube Data API key from your Google Cloud project.')
    data,_=request('https://www.googleapis.com/youtube/v3/videos?'+urllib.parse.urlencode({'part':'statistics','id':vid,'key':key}))
    item=next((i for i in data.get('items',[]) if i.get('id')==vid),None)
    if not item:raise ValueError('Video unavailable or not publicly accessible.')
    stats=item.get('statistics',{})
    return {'platform':'youtube','id':vid,'url':'https://www.youtube.com/watch?v='+vid,'counts':{'Views':count(stats.get('viewCount')),'Likes':count(stats.get('likeCount')),'Comments':count(stats.get('commentCount'))}}

def bluesky_uri(value):
    if not isinstance(value,str) or len(value)>2048:raise ValueError('Enter a Bluesky post URL or AT URI.')
    p=urllib.parse.urlsplit(value);actor='';rkey=''
    if p.scheme=='at' and not p.query and not p.fragment:
        parts=p.path.split('/')
        if len(parts)==3 and parts[1]=='app.bsky.feed.post':actor=p.netloc;rkey=parts[2]
    elif p.scheme=='https' and p.netloc=='bsky.app':
        parts=p.path.split('/')
        if len(parts)==5 and parts[1]=='profile' and parts[3]=='post':actor=parts[2];rkey=parts[4]
    if not RKEY.fullmatch(rkey) or not actor:raise ValueError('Enter a valid bsky.app post URL or AT URI.')
    if not DID.fullmatch(actor):
        if not HANDLE.fullmatch(actor) or '.' not in actor:raise ValueError('Invalid Bluesky handle.')
        d,_=request(BSKY_PUBLIC+'app.bsky.actor.getProfile?'+urllib.parse.urlencode({'actor':actor}))
        actor=d.get('did','')
    if not DID.fullmatch(actor):raise ValueError('Could not resolve Bluesky post author.')
    return f'at://{actor}/app.bsky.feed.post/{rkey}',f'https://bsky.app/profile/{actor}/post/{rkey}'

def bluesky_stats(value):
    uri,url=bluesky_uri(value)
    data,_=request(BSKY_PUBLIC+'app.bsky.feed.getPosts?'+urllib.parse.urlencode({'uris':uri}))
    p=next((i for i in data.get('posts',[]) if i.get('uri')==uri),None)
    if not p:raise ValueError('Post unavailable or not publicly accessible.')
    return {'platform':'bluesky','id':uri,'url':url,'counts':{'Likes':count(p.get('likeCount')),'Replies':count(p.get('replyCount')),'Reposts':count(p.get('repostCount')),'Quotes':count(p.get('quoteCount'))}}

# Telegram channel-only integrations. Never send DMs or discover recipients.
TELEGRAM='https://api.telegram.org/bot'
TG_TOKEN=re.compile(r'[0-9]{5,16}:[A-Za-z0-9_-]{20,100}\Z')
TG_CHANNEL=re.compile(r'(?:-100[0-9]{5,16}|@[A-Za-z][A-Za-z0-9_]{4,31})\Z')
def telegram_call(token,method,parameters,publish=False):
    if not isinstance(token,str) or not TG_TOKEN.fullmatch(token):raise ValueError('Use a BotFather bot token.')
    data,_=request(TELEGRAM+token+'/'+method,'POST',json.dumps(parameters).encode(),{'Content-Type':'application/json'},publish=publish)
    if data.get('ok') is not True or not isinstance(data.get('result'),dict):
        if publish:raise PublishUncertain('Telegram did not confirm a channel post. Check the channel before retrying.')
        raise PublishRejected('Telegram did not verify the bot or channel.')
    return data['result']
def telegram_credentials(token,channel):
    if not isinstance(channel,str) or not TG_CHANNEL.fullmatch(channel):raise ValueError('Enter an owned channel @username or -100 channel ID.')
    bot=telegram_call(token,'getMe',{})
    chat=telegram_call(token,'getChat',{'chat_id':channel})
    bot_id=bot.get('id');chat_id=chat.get('id')
    if type(bot_id)!=int or bot_id<=0 or chat.get('type')!='channel' or type(chat_id)!=int or not str(chat_id).startswith('-100'):
        raise PublishRejected('Only verified Telegram broadcast channels are supported.')
    member=telegram_call(token,'getChatMember',{'chat_id':chat_id,'user_id':bot_id})
    if member.get('status')!='administrator' or member.get('can_post_messages') is not True:raise PublishRejected('Add the bot as a channel administrator with permission to post.')
    return {'token':token,'chat_id':chat_id,'bot_id':bot_id,'channel_title':str(chat.get('title','Channel'))[:100]}
def telegram_publish(config,caption,media):
    # Recheck the bot and exact channel identity; no recipient expansion.
    current=telegram_credentials(config['token'],str(config['chat_id']))
    if current['bot_id']!=config['bot_id'] or current['chat_id']!=config['chat_id']:raise PublishRejected('Telegram channel or bot changed. Reconnect and review.')
    if not caption or len(caption)>1024:raise PublishRejected('Telegram captions in this app are limited to 1024 characters.')
    if media:
        if media.stat().st_size>20*1024*1024:raise PublishRejected('Telegram video exceeds the app’s 20 MiB limit; export manually.')
        boundary='ugn'+secrets.token_hex(16)
        body=b''
        for k,v in [('chat_id',str(config['chat_id'])),('caption',caption),('supports_streaming','true')]:
            body+=(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n'+v+'\r\n').encode()
        body+=(f'--{boundary}\r\nContent-Disposition: form-data; name="video"; filename="UGN-promo.mp4"\r\nContent-Type: video/mp4\r\n\r\n').encode()+media.read_bytes()+f'\r\n--{boundary}--\r\n'.encode()
        data,_=request(TELEGRAM+config['token']+'/sendVideo','POST',body,{'Content-Type':'multipart/form-data; boundary='+boundary},timeout=180,publish=True)
        if data.get('ok') is not True or not isinstance(data.get('result'),dict):raise PublishUncertain('Telegram did not confirm video posting. Check the channel.')
        result=data['result']
    else:result=telegram_call(config['token'],'sendMessage',{'chat_id':config['chat_id'],'text':caption},publish=True)
    mid=result.get('message_id');chat=result.get('chat',{})
    if type(mid)!=int or mid<=0 or chat.get('id')!=config['chat_id']:raise PublishUncertain('Telegram post identity could not be confirmed. Check the channel.')
    username=chat.get('username','')
    url=f'https://t.me/{username}/{mid}' if isinstance(username,str) and re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{4,31}',username) else f'https://t.me/c/{str(config["chat_id"])[4:]}/{mid}'
    return {'id':str(config['chat_id'])+':'+str(mid),'url':url,'detail':'Telegram channel post confirmed'}

# Text-only integrations: direct official HTTPS endpoints, no redirects or remote media staging.
MASTODON_HOSTS=('mastodon.social','mastodon.online','mas.to')
THREADS_API='https://graph.threads.net/v1.0'
def token_headers(token):
    if not isinstance(token,str) or not re.fullmatch(r'[A-Za-z0-9_.~+/-]{20,2048}={0,2}',token):raise ValueError('Enter a valid user access token.')
    return {'Authorization':'Bearer '+token,'Content-Type':'application/x-www-form-urlencoded'}

def mastodon_credentials(host,token):
    if host not in MASTODON_HOSTS:raise ValueError('Choose a supported Mastodon server.')
    d,_=request('https://'+host+'/api/v1/accounts/verify_credentials',headers=token_headers(token))
    aid=str(d.get('id',''));name=d.get('username','')
    if not aid.isdigit() or not re.fullmatch(r'[A-Za-z0-9_]{1,64}',name):raise PublishRejected('Could not verify Mastodon account.')
    return {'host':host,'token':token,'id':aid,'username':name}

def mastodon_publish(config,caption,media):
    if media:raise PublishRejected('Mastodon automatic posting in this preview is text only.')
    if not 0<len(caption)<=500:raise PublishRejected('Mastodon caption must be 1–500 characters.')
    actual=mastodon_credentials(config['host'],config['token'])
    if actual['id']!=config['id']:raise PublishRejected('Mastodon account changed. Reconnect and review.')
    headers=token_headers(config['token']);headers['Idempotency-Key']=secrets.token_hex(16)
    url='https://'+config['host']
    d,_=request(url+'/api/v1/statuses','POST',urllib.parse.urlencode({'status':caption,'visibility':'public'}).encode(),headers,publish=True)
    sid=str(d.get('id',''))
    if not sid.isdigit() or str((d.get('account') or {}).get('id',''))!=config['id']:raise PublishUncertain('Check Mastodon; response did not confirm the expected account.')
    return {'id':sid,'url':url+'/@'+actual['username']+'/'+sid,'detail':'Mastodon status confirmed'}

def threads_credentials(token):
    d,_=request(THREADS_API+'/me?fields=id,username',headers=token_headers(token))
    uid=str(d.get('id',''));name=d.get('username','')
    if not uid.isdigit() or not re.fullmatch(r'[A-Za-z0-9_.]{1,64}',name):raise PublishRejected('Could not verify Threads account.')
    return {'token':token,'id':uid,'username':name}

def threads_publish(config,caption,media):
    if media:raise PublishRejected('Threads automatic posting is text only. Upload local videos manually.')
    if not 0<len(caption)<=500:raise PublishRejected('Threads caption must be 1–500 characters.')
    actual=threads_credentials(config['token'])
    if actual['id']!=config['id']:raise PublishRejected('Threads account changed. Reconnect and review.')
    headers=token_headers(config['token']);base=THREADS_API+'/'+config['id']
    d,_=request(base+'/threads','POST',urllib.parse.urlencode({'media_type':'TEXT','text':caption,'auto_publish_text':'false'}).encode(),headers)
    cid=str(d.get('id',''))
    if not cid.isdigit():raise PublishRejected('Threads did not create a text container.')
    d,_=request(base+'/threads_publish','POST',urllib.parse.urlencode({'creation_id':cid}).encode(),headers,publish=True)
    sid=str(d.get('id',''))
    if not sid.isdigit():raise PublishUncertain('Threads did not confirm publication. Check the account before retrying.')
    return {'id':sid,'url':'','detail':'Threads publication confirmed (post ID '+sid+')'}
