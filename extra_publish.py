"""Opt-in LinkedIn personal text shares and Slack incoming webhook messages."""
import json,re,urllib.parse,urllib.request,urllib.error
from publishers import request, token_headers, OPENER, PublishRejected, PublishUncertain

def linkedin_credentials(token):
    u,_=request('https://api.linkedin.com/v2/userinfo',headers=token_headers(token))
    uid=u.get('sub');name=u.get('name')
    if not isinstance(uid,str) or not re.fullmatch(r'[\w-]{1,128}',uid,re.ASCII) or not isinstance(name,str) or not name.strip():
        raise PublishRejected('LinkedIn account verification failed. Enable OpenID Connect and profile scope.')
    return {'id':uid,'name':name[:150],'token':token}

def linkedin_publish(cfg,caption,media):
    if media:raise PublishRejected('LinkedIn auto publishing supports text only.')
    if linkedin_credentials(cfg['token'])['id']!=cfg['id']:raise PublishRejected('LinkedIn account changed; reconnect and review.')
    headers=token_headers(cfg['token']);headers.update({'Content-Type':'application/json','X-Restli-Protocol-Version':'2.0.0'})
    payload={'author':'urn:li:person:'+cfg['id'],'lifecycleState':'PUBLISHED','specificContent':{'com.linkedin.ugc.ShareContent':{'shareCommentary':{'text':caption},'shareMediaCategory':'NONE'}},'visibility':{'com.linkedin.ugc.MemberNetworkVisibility':'PUBLIC'}}
    _,h=request('https://api.linkedin.com/v2/ugcPosts','POST',json.dumps(payload).encode(),headers,publish=True)
    receipt=next((v for k,v in h.items() if k.lower()=='x-restli-id'),None)
    if not isinstance(receipt,str) or not re.fullmatch(r'urn:li:(?:ugcPost|share):\d+',receipt):raise PublishUncertain('LinkedIn did not return a valid post ID. Check your profile.')
    return {'id':receipt,'url':'https://www.linkedin.com/feed/update/'+receipt+'/','detail':'LinkedIn confirmed public text share.'}

def slack_credentials(url,label):
    if not isinstance(url,str) or not re.fullmatch(r'https://hooks\.slack\.com/services/[A-Z0-9]{6,30}/[A-Z0-9]{6,30}/[A-Za-z0-9]{10,150}',url):
        raise ValueError('Use an official hooks.slack.com incoming webhook URL.')
    if not isinstance(label,str) or not 1<=len(label.strip())<=100:raise ValueError('Enter a workspace and channel label for review.')
    return {'webhook':url,'name':label.strip()}

def slack_publish(cfg,caption,media):
    if media:raise PublishRejected('Slack webhook integration supports text only.')
    cfg=slack_credentials(cfg['webhook'],cfg['name'])
    # Prevent mention syntax or injected formatting from notifying unintended recipients.
    safe=caption.replace('&','&amp;').replace('<','&lt;').replace('>','&gt;')
    payload={'text':safe,'mrkdwn':False,'unfurl_links':False,'unfurl_media':False}
    req=urllib.request.Request(cfg['webhook'],data=json.dumps(payload).encode(),method='POST',headers={'Content-Type':'application/json'})
    try:
        with OPENER.open(req,timeout=45) as r:
            if r.status!=200 or r.read(64).strip()!=b'ok':raise PublishUncertain('Slack did not confirm delivery. Check the channel.')
    except urllib.error.HTTPError as e:
        if e.code>=500 or e.code in (408,429):raise PublishUncertain('Slack receipt uncertain. Check the channel.') from None
        raise PublishRejected('Slack rejected the webhook. Check channel permissions and credentials.') from None
    except (OSError,ValueError):raise PublishUncertain('Slack receipt uncertain. Check the channel.') from None
    return {'id':'','url':'','detail':'Slack webhook confirmed delivery (no message ID returned).'}
