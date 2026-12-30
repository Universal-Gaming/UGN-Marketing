"""Meta Graph v27.0 Page publishing and professional Instagram local Reels.
No hosted media, personal profiles, direct messages, or automatic retries.
"""
import re,time,urllib.parse
from publishers import request,token_headers,PublishRejected,PublishUncertain,MAX_VIDEO
VERSION='v27.0'
GRAPH='https://graph.facebook.com/'+VERSION
UPLOAD='https://rupload.facebook.com'

def numeric(value):
    value=str(value or '')
    if not re.fullmatch(r'[0-9]{1,32}',value):raise ValueError('Enter a numeric Meta Page ID.')
    return value

def call(token,path,params=None,publish=False):
    headers=token_headers(token)
    if params is None:d,_=request(GRAPH+'/'+path,headers=headers,timeout=30)
    else:d,_=request(GRAPH+'/'+path,'POST',urllib.parse.urlencode(params).encode(),headers,timeout=60,publish=publish)
    if not isinstance(d,dict) or d.get('error'):
        if publish:raise PublishUncertain('Meta did not return a confirmed result. Check the destination.')
        raise PublishRejected('Meta request failed. Check account permissions.')
    return d

def facebook_credentials(page,token):
    page=numeric(page)
    d=call(token,'me?fields=id,name,category')
    if str(d.get('id'))!=page or not isinstance(d.get('category'),str) or not d['category'] or not isinstance(d.get('name'),str) or not d['name']:
        raise PublishRejected('Use a Page access token for the selected Page, not a personal profile token.')
    return {'id':page,'token':token,'name':d['name'][:150]}

def instagram_credentials(page,token):
    page=numeric(page)
    d=call(token,page+'?fields=id,instagram_business_account{id,username}')
    account=d.get('instagram_business_account') or {}
    uid=str(account.get('id',''));name=account.get('username','')
    if str(d.get('id'))!=page or not re.fullmatch(r'[0-9]{1,32}',uid) or not re.fullmatch(r'[A-Za-z0-9_.]{1,64}',name):
        raise PublishRejected('No linked professional Instagram account found. Use an authorized Facebook Login for Business user token.')
    return {'page':page,'id':uid,'token':token,'name':name}

def media_bytes(media):
    if not media or not media.is_file() or not 0<media.stat().st_size<=MAX_VIDEO:raise PublishRejected('Choose an MP4 under 100 MiB.')
    data=media.read_bytes()
    if len(data)<12 or len(data)>MAX_VIDEO or data[4:8]!=b'ftyp':raise PublishRejected('Expected a standard MP4.')
    return data

def upload_bytes(token,kind,cid,data):
    url=UPLOAD+'/'+kind+'/'+VERSION+'/'+numeric(cid)
    headers={'Authorization':'OAuth '+token,'offset':'0','file_size':str(len(data)),'Content-Type':'application/octet-stream'}
    d,_=request(url,'POST',data,headers,timeout=180)
    if not isinstance(d,dict) or d.get('success') is not True:raise PublishRejected('Meta did not accept the video upload.')

def wait_instagram(token,cid):
    for i in range(5):
        d=call(token,numeric(cid)+'?fields=status_code')
        status=d.get('status_code')
        if status=='FINISHED':return
        if status=='PUBLISHED':raise PublishUncertain('Instagram container is already published. Check the account.')
        if status in ('ERROR','EXPIRED'):raise PublishRejected('Instagram rejected or expired the video container.')
        if i<4:time.sleep(60)
    raise PublishRejected('Instagram video was not ready within five checks. Review the video before retrying.')

def instagram_publish(config,post,caption,media):
    data=media_bytes(media);actual=instagram_credentials(config['page'],config['token'])
    if actual['id']!=config['id']:raise PublishRejected('Linked Instagram account changed. Reconnect and review.')
    token=config['token'];uid=numeric(config['id'])
    d=call(token,uid+'/media',{'media_type':'REELS','upload_type':'resumable','caption':caption,'share_to_feed':'true','is_ai_generated':str(bool(post.get('synthetic',True))).lower()})
    cid=numeric(d.get('id'))
    upload_bytes(token,'ig-api-upload',cid,data)
    wait_instagram(token,cid)
    d=call(token,uid+'/media_publish',{'creation_id':cid},publish=True)
    sid=str(d.get('id',''))
    if not re.fullmatch(r'[0-9]{1,32}',sid):raise PublishUncertain('Instagram did not confirm the post ID. Check the account before retrying.')
    return {'id':sid,'url':'','detail':'Instagram Reel publication confirmed (media ID '+sid+')'}

def facebook_publish(config,post,caption,media):
    actual=facebook_credentials(config['id'],config['token']);page=actual['id'];token=config['token']
    if not media:
        d=call(token,page+'/feed',{'message':caption},publish=True)
        sid=str(d.get('id',''))
        if not re.fullmatch(re.escape(page)+r'_[0-9]+',sid):raise PublishUncertain('Facebook did not confirm the expected Page post.')
        return {'id':sid,'url':'https://www.facebook.com/'+sid,'detail':'Facebook Page post confirmed'}
    data=media_bytes(media)
    d=call(token,page+'/video_reels',{'upload_phase':'start'});vid=numeric(d.get('video_id'))
    upload_bytes(token,'video-upload',vid,data)
    d=call(token,page+'/video_reels',{'upload_phase':'finish','video_id':vid,'video_state':'PUBLISHED','title':post['title'],'description':caption,'is_ai_generated':str(bool(post.get('synthetic',True))).lower()},publish=True)
    if d.get('success') is not True:raise PublishUncertain('Facebook did not confirm the Reel request. Check the Page.')
    # Finish acknowledges asynchronous processing, not publication.
    try:
        for i in range(5):
            status=call(token,vid+'?fields=status').get('status') or {}
            if (status.get('publishing_phase') or {}).get('status')=='complete' and status.get('video_status')=='ready':
                return {'id':vid,'url':'https://www.facebook.com/reel/'+vid,'detail':'Facebook Reel publication confirmed'}
            if i<4:time.sleep(30)
    except (PublishRejected,ValueError):pass
    raise PublishUncertain('Facebook accepted the Reel but publication has not been confirmed. Check the Page before retrying.')
