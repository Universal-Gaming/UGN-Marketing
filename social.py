"""Local campaign planner, asset manager and opt-in publishing scheduler."""
from __future__ import annotations
import copy, datetime as dt, hashlib, hmac, json, math, os, re, secrets, shutil, subprocess, tempfile, threading, time, uuid, zipfile
from pathlib import Path
from publishers import check_webhook, discord_publish, youtube_publish, bluesky_publish, bluesky_session, bluesky_credentials, telegram_credentials, telegram_publish, mastodon_credentials, mastodon_publish, threads_credentials, threads_publish, private_write, private_read, PublishRejected, PublishUncertain, MAX_VIDEO

from tiktok_upload import credentials as tiktok_credentials,inbox as tiktok_inbox
from meta_publish import facebook_credentials,instagram_credentials,facebook_publish,instagram_publish
from extra_publish import linkedin_credentials,linkedin_publish,slack_credentials,slack_publish
from profiles import load_profiles,save_profiles,profile_values,profile_id

PLATFORMS={
 'discord':{'name':'Discord','auto':True,'url':'https://discord.com/app','note':'Official webhook · text or MP4 ≤8 MiB'},
 'youtube':{'name':'YouTube','auto':True,'url':'https://studio.youtube.com/','note':'Official Data API · local OAuth consent and upload quota'},
 'tiktok':{'name':'TikTok','auto':False,'url':'https://www.tiktok.com/upload','note':'Official inbox draft transfer with approved video.upload token; finish posting in TikTok'},
 'instagram':{'name':'Instagram','auto':True,'url':'https://www.instagram.com/','note':'Professional account Reels via Facebook Login for Business'},
 'facebook':{'name':'Facebook','auto':True,'url':'https://www.facebook.com/','note':'Owned Page text or Reels · Page access token'},
 'x':{'name':'X','auto':False,'url':'https://x.com/compose/post','note':'Manual composer · API not connected'},
 'reddit':{'name':'Reddit','auto':False,'url':'https://www.reddit.com/submit','note':'Manual composer · respect subreddit rules'},
 'telegram':{'name':'Telegram','auto':True,'url':'https://web.telegram.org/','note':'Owned broadcast channel · bot text or MP4 up to 20 MiB'},
 'mastodon':{'name':'Mastodon','auto':True,'url':'https://mastodon.social/','note':'Official API · public text only; supported servers'},
 'threads':{'name':'Threads','auto':True,'url':'https://www.threads.com/','note':'Official API · text only; approved developer token required'},
 'linkedin':{'name':'LinkedIn','auto':True,'url':'https://www.linkedin.com/feed/','note':'Personal public text shares · approved w_member_social token'},
 'slack':{'name':'Slack','auto':True,'url':'https://app.slack.com/','note':'Incoming webhook · text only, user-supplied destination label'},
 'pinterest':{'name':'Pinterest','auto':False,'url':'https://www.pinterest.com/pin-creation-tool/','note':'Manual Pin composer and export'},
 'bluesky':{'name':'Bluesky','auto':True,'url':'https://bsky.app/','note':'Official API · text and links only; media manual'}
}
ID=re.compile(r'^[0-9a-f]{32}$')
def new_id():return uuid.uuid4().hex
def account_brand(brand):return brand

def caption_for(brand,caption,platform,brands):
    if platform not in ('x','bluesky','telegram','mastodon','threads'):return caption
    limit={'x':280,'bluesky':300,'telegram':1024,'mastodon':500,'threads':500}[platform]
    if len(caption)<=limit:return caption
    link=brands[brand]['site']
    if not link or link not in caption or len(link)>limit-3:return caption[:limit-1].rstrip()+'…'
    clean=caption.replace(link,'').strip()
    return clean[:limit-len(link)-3].rstrip()+'…\n'+link

def template(brand,topic,brands):
    b=brands[brand];topic=topic.strip()
    title=topic or ('Discover '+b['name'])
    opening=(topic+'. ' if topic else '')+b['starter']
    caption="\n\n".join(x for x in (opening, "\n".join(label+": "+b[key] for label,key in (("Website","site"),("Community","community")) if b[key]), b["tags"]) if x)
    return {'title':title[:100],'caption':caption[:1800],'prompt':b['prompt'],'brand':brand}

def validate(payload,brands):
    if not isinstance(payload,dict):raise ValueError('Expected a campaign object.')
    brand=payload.get('brand','')
    if brand not in brands:raise ValueError('Unknown brand.')
    title=payload.get('title','');caption=payload.get('caption','');prompt=payload.get('prompt','')
    if not isinstance(title,str) or not 1<=len(title.strip())<=100:raise ValueError('Title must be 1–100 characters.')
    if not isinstance(caption,str) or not 1<=len(caption.strip())<=1800:raise ValueError('Caption must be 1–1800 characters.')
    if not isinstance(prompt,str) or len(prompt)>4000:raise ValueError('Video prompt must be up to 4000 characters.')
    due=payload.get('due')
    if isinstance(due,bool) or not isinstance(due,(int,float)) or not math.isfinite(due) or not 0<due<4102444800:raise ValueError('Choose a valid date/time.')
    chosen=payload.get('targets')
    if not isinstance(chosen,list) or not 1<=len(chosen)<=len(PLATFORMS):raise ValueError('Choose at least one destination.')
    targets=[]
    for item in chosen:
        if not isinstance(item,dict):raise ValueError('Invalid destination.')
        key=item.get('platform');mode=item.get('mode','manual')
        if key not in PLATFORMS or key in [t['platform'] for t in targets] or mode not in ('manual','auto') or (mode=='auto' and not PLATFORMS[key]['auto']):raise ValueError('Invalid or repeated platform.')
        targets.append({'platform':key,'mode':mode,'status':'draft'})
    asset=payload.get('asset','')
    if not isinstance(asset,str) or (asset and not re.fullmatch(r'[gu]:[0-9a-f]{32}',asset)):raise ValueError('Invalid video asset.')
    render=payload.get('render',False)
    if not isinstance(render,bool):raise ValueError('Invalid render selection.')
    if render and (asset or len(prompt.strip())<3):raise ValueError('Choose either a video asset or prompt-based generation, not both.')
    privacy=payload.get('privacy','private')
    made=payload.get('made_for_kids',False);synthetic=payload.get('synthetic',True)
    if privacy not in ('private','unlisted','public') or type(made)!=bool or type(synthetic)!=bool:raise ValueError('Invalid YouTube audience settings.')
    if render or asset.startswith('g:'):synthetic=True
    return dict(brand=brand,title=title.strip(),caption=caption.strip(),prompt=prompt.strip(),due=float(due),targets=targets,asset=asset,render=render,privacy=privacy,made_for_kids=made,synthetic=synthetic)

class SocialManager:
    def __init__(self,studio,start_worker=True):
        self.studio=studio;self.data=studio.data;self.db=self.data/'social.json';self.uploads=self.data/'social-assets';self.exports=self.data/'exports';self.private=self.data/'private';self.narrations=self.data/'narrations'
        for p in (self.uploads,self.exports,self.private,self.narrations):p.mkdir(exist_ok=True)
        self.lock=threading.RLock();self.montage_lock=threading.Lock();self.review_key=secrets.token_bytes(32);self.ai_lock=threading.Lock();self.wake=threading.Event();self.stop=False
        saved=json.loads(self.db.read_text(encoding='utf-8')) if self.db.exists() else {'posts':[],'assets':[]}
        self.posts=saved['posts'];self.assets=saved['assets'];self.production=saved.get('production',{'scripts':[],'timelines':[],'strategies':[]});self.brands=load_profiles(self.data);self.production.setdefault('voiceovers',[]);self.production.setdefault('auto_videos',[]);self.production.setdefault('transcripts',[]);self.production.setdefault('brand_voices',{});self.production.setdefault('video_reviews',[]);self.production.setdefault('campaign_packages',[])
        for p in self.posts:
            for t in p['targets']:
                if t['status']=='sending':t.update(status='needs_review',detail='Interrupted during upload. Check the destination before retrying.')
            if p.get('render_stage')=='submitting':p.update(render_stage='failed',render_detail='Interrupted while requesting generation. Check video queue; select the clip or duplicate as a draft.')
        self.save()
        self.worker=None
        if start_worker:
            self.worker=threading.Thread(target=self.run,daemon=True);self.worker.start()

    def add_profile(self,payload):
        values=profile_values(payload)
        with self.lock:
            key=profile_id(); self.brands[key]=values
            save_profiles(self.data,self.brands)
            return key

    def update_profile(self,key,payload):
        values=profile_values(payload)
        with self.lock:
            if key not in self.brands:raise ValueError('Unknown profile.')
            if any(p['brand']==key and any(t['status'] in ('scheduled','waiting_media','sending') for t in p['targets']) for p in self.posts):raise ValueError('Cancel or finish scheduled campaigns before editing this profile.')
            self.brands[key]=values;save_profiles(self.data,self.brands)

    def save(self):
        tmp=self.db.with_suffix('.tmp')
        tmp.write_text(json.dumps({'posts':self.posts,'assets':self.assets,'production':self.production},ensure_ascii=False,indent=2),encoding='utf-8');tmp.replace(self.db)

    def get(self,id):
        p=next((p for p in self.posts if p['id']==id),None)
        if not p:raise ValueError('Unknown campaign.')
        return p

    def credential_path(self,brand,key):
        return self.private/f'{key}-{account_brand(brand)}.json'
    def config(self,brand,key):
        p=self.credential_path(brand,key)
        if not p.is_file():return None
        try:return private_read(p)
        except (OSError,ValueError,KeyError,TypeError):return None
    def fingerprint(self,brand,key):
        c=self.config(brand,key)
        return hashlib.sha256(json.dumps(c,sort_keys=True).encode()).hexdigest() if c else None
    def connections(self):
        return {b:{p:bool(self.config(b,p)) for p in ('discord','youtube','bluesky','telegram','mastodon','threads','facebook','instagram','tiktok','linkedin','slack')} for b in self.brands}
    def telegram_destination(self,brand):
        c=self.config(brand,'telegram')
        return (str(c.get('channel_title','Channel'))+' ('+str(c.get('chat_id',''))+')') if c else ''
    def connect_discord(self,brand,webhook):
        if brand not in self.brands:raise ValueError('Unknown brand.')
        url=check_webhook(webhook)
        with self.lock:private_write(self.credential_path(brand,'discord'),{'webhook':url})
    def connect_bluesky(self,brand,handle,password):
        if brand not in self.brands:raise ValueError('Unknown brand.')
        config=bluesky_credentials(handle,password)
        try:session=bluesky_session(config)
        except PublishRejected as e:raise ValueError(str(e)) from None
        config['did']=session['did']
        with self.lock:
            if any(p['brand']==brand and any(t['platform']=='bluesky' and t['status']=='sending' for t in p['targets']) for p in self.posts):raise ValueError('Wait for active upload to finish.')
            private_write(self.credential_path(brand,'bluesky'),config)
    def connect_telegram(self,brand,token,channel):
        if brand not in self.brands:raise ValueError('Unknown brand.')
        try:config=telegram_credentials(token,channel)
        except PublishRejected as e:raise ValueError(str(e)) from None
        with self.lock:
            if any(p['brand']==brand and any(t['platform']=='telegram' and t['status']=='sending' for t in p['targets']) for p in self.posts):raise ValueError('Wait for active upload to finish.')
            private_write(self.credential_path(brand,'telegram'),config)
    def connect_text_social(self,brand,key,data):
        if brand not in self.brands or key not in ('mastodon','threads','facebook','instagram','tiktok','linkedin','slack'):raise ValueError('Unknown connection.')
        try:
            if key=='mastodon':cfg=mastodon_credentials(data.get('host'),data.get('token'))
            elif key=='threads':cfg=threads_credentials(data.get('token'))
            elif key=='facebook':cfg=facebook_credentials(data.get('page'),data.get('token'))
            elif key=='tiktok':cfg=tiktok_credentials(data.get('token'))
            elif key=='linkedin':cfg=linkedin_credentials(data.get('token'))
            elif key=='slack':cfg=slack_credentials(data.get('token'),data.get('label'))
            else:cfg=instagram_credentials(data.get('page'),data.get('token'))
        except PublishRejected as e:raise ValueError(str(e)) from None
        with self.lock:
            if any(p['brand']==brand and any(t['platform']==key and t['status']=='sending' for t in p['targets']) for p in self.posts):raise ValueError('Wait for active upload to finish.')
            private_write(self.credential_path(brand,key),cfg)
    def text_destination(self,brand,key):
        cfg=self.config(brand,key)
        if not cfg:return ''
        if key=='slack':return cfg['name']+' (user-supplied label; verify webhook channel)'
        if key in ('facebook','instagram','tiktok','linkedin'):return ('@' if key=='instagram' else '')+cfg['name']+' ('+cfg['id']+')'
        return '@'+cfg['username']+('@'+cfg['host'] if key=='mastodon' else ' (Threads)')
    def send_tiktok(self,data):
        if data.get('confirm') is not True:raise ValueError('Confirm the TikTok inbox transfer.')
        with self.lock:
            p=self.get(data.get('id'));t=next((t for t in p['targets'] if t['platform']=='tiktok'),None)
            cfg=self.config(p['brand'],'tiktok')
            if not t or t['mode']!='manual' or t['status']!='manual_ready' or t.get('receipt'):raise ValueError('Only a ready, not-yet-transferred TikTok draft may be uploaded.')
            if not cfg or data.get('destination')!=self.text_destination(p['brand'],'tiktok'):raise ValueError('Connect and review the current TikTok account.')
            src=self.asset_path(p['asset'])
            if not src:raise ValueError('Choose a ready MP4.')
            t.update(status='sending',detail='Sending approved MP4 to TikTok inbox',attempted=time.time());self.save()
        try:
            receipt=tiktok_inbox(cfg,src)
            update={'status':'manual_ready','receipt':receipt,'detail':receipt['detail']}
        except PublishRejected as e:update={'status':'failed','detail':str(e)}
        except Exception:update={'status':'needs_review','detail':'TikTok inbox delivery is uncertain. Check the account before trying again.'}
        with self.lock:t.update(update);self.save()
        if update['status']!='manual_ready':raise ValueError(update['detail'])
        return receipt

    def move_draft(self,data):
        due=data.get('due');expected=data.get('expected_due')
        if type(due) not in (int,float) or not math.isfinite(due) or not time.time()-60<=due<4102444800 or type(expected) not in (int,float):raise ValueError('Choose a future draft date.')
        with self.lock:
            p=self.get(data.get('id'))
            if p['due']!=expected or any(t['status']!='draft' for t in p['targets']):raise ValueError('Draft changed or was scheduled. Refresh before moving it.')
            p.update(due=float(due),updated=time.time());self.save()
            return copy.deepcopy(p)

    def production_snapshot(self):
        with self.lock:return copy.deepcopy(self.production)

    def save_production(self,kind,values):
        with self.lock:
            entry=dict(values,id=new_id(),created=time.time())
            self.production[kind]=[entry,*self.production[kind]][:30];self.save()
            return copy.deepcopy(entry)

    def strategy_create(self,data):
        from campaigns import brief_drafts
        if data.get('confirm') is not True:raise ValueError('Confirm draft-only strategy creation.')
        with self.lock:
            plan=next((p for p in self.production['strategies'] if p['id']==data.get('id')),None)
            if not plan:raise ValueError('Choose a saved strategy.')
            if any(p.get('strategy_id')==plan['id'] for p in self.posts):raise ValueError('Drafts already exist for this strategy.')
            created=brief_drafts(dict(plan,start=time.time()+3600),self.brands,PLATFORMS,validate)
            if len(self.posts)+len(created)>5000:raise ValueError('Draft history limit reached.')
            for p in created:p['strategy_id']=plan['id']
            self.posts.extend(created);self.save()
            return copy.deepcopy(created)

    def save_timeline(self,data):
        from timeline import timeline_values
        values=timeline_values(data)
        with self.lock:
            if any(not self.asset_path(c['asset']) for c in values['clips']):raise ValueError('Choose available source videos.')
        return self.save_production('timelines',values)

    def timeline_render(self,data):
        from timeline import timeline_values,render_timeline
        values=timeline_values(data)
        if data.get('confirm') is not True:raise ValueError('Confirm local timeline render.')
        with self.lock:
            sources=[self.asset_path(c['asset']) for c in values['clips']]
            ids=[c['asset'] for c in values['clips']]
            synthetic=any(i.startswith('g:') or any(a.get('synthetic') for a in self.assets if 'u:'+a['id']==i) for i in ids)
        if any(not p or p.stat().st_size>MAX_VIDEO for p in sources):raise ValueError('Every clip must be an available MP4 under 100 MiB.')
        if not self.montage_lock.acquire(blocking=False):raise ValueError('Another media edit is running.')
        nid=new_id();dest=self.uploads/(nid+'.mp4')
        try:
            with tempfile.TemporaryDirectory(dir=self.uploads) as tmp:
                out=Path(tmp)/'timeline.mp4';render_timeline(values,sources,out)
                if not out.is_file() or not 0<out.stat().st_size<=MAX_VIDEO:raise ValueError('Timeline output exceeds 100 MiB or is empty.')
                out.replace(dest)
            with self.lock:self.assets.append({'id':nid,'name':values['title'],'size':dest.stat().st_size,'created':time.time(),'synthetic':synthetic,'type':'Timeline MP4'});self.save()
            return 'u:'+nid
        finally:self.montage_lock.release()

    def timed_voice(self,data):
        from production import timed_voice
        from narration import mux
        from dependencies import ffmpeg_path
        if data.get('confirm') is not True:raise ValueError('Confirm local voiceover rendering.')
        mode=data.get('mode','audio')
        if mode not in ('audio','video','captioned'):raise ValueError('Choose voiceover output.')
        src=None
        if mode!='audio':
            with self.lock:src=self.asset_path(data.get('asset'))
            if not src or src.stat().st_size>MAX_VIDEO:raise ValueError('Choose a saved video under 100 MiB.')
            if data.get('replace_audio') is not True:raise ValueError('Confirm the original audio will be replaced in the new copy.')
        if not self.montage_lock.acquire(blocking=False):raise ValueError('Another media edit is running.')
        nid=new_id();voicefile=self.narrations/(nid+'.wav');subsfile=self.narrations/(nid+'.srt');dest=self.uploads/(nid+'.mp4')
        try:
            with tempfile.TemporaryDirectory(dir=self.narrations) as work:
                folder=Path(work);wav,subs,cues,duration=timed_voice(data.get('scenes'),data.get('voice',''),data.get('rate',0),folder)
                if src:
                    out=folder/'narrated.mp4';mux(src,wav,out,duration)
                    if mode=='captioned':
                        final=folder/'captioned.mp4'
                        subprocess.run([ffmpeg_path(),'-hide_banner','-loglevel','error','-nostdin','-y','-i',str(out.resolve()),'-map','0:v:0','-map','0:a:0?','-vf','subtitles=narration.srt','-c:v','libx264','-threads','2','-preset','fast','-crf','23','-pix_fmt','yuv420p','-c:a','copy','-movflags','+faststart',str(final.resolve())],cwd=folder,check=True,timeout=600)
                        out=final
                    if not out.is_file() or not 0<out.stat().st_size<=MAX_VIDEO:raise ValueError('Voiceover video exceeds 100 MiB or is empty.')
                    out.replace(dest)
                wav.replace(voicefile);subs.replace(subsfile)
            result={'wav':'/narration/'+nid+'.wav','srt':'/narration/'+nid+'.srt','cues':cues,'duration':duration}
            if src:
                with self.lock:self.assets.append({'id':nid,'name':'Script voiceover','size':dest.stat().st_size,'created':time.time(),'synthetic':True,'type':'Timed voiceover MP4'});self.save()
                result['asset']='u:'+nid
            self.save_production('voiceovers',result)
            return result
        except (OSError,subprocess.SubprocessError):raise ValueError('Local voiceover render failed. Check Windows speech and FFmpeg.') from None
        finally:self.montage_lock.release()

    def save_brand_voice(self,data):
        from creative16 import voice_values
        brand=data.get('brand');values=voice_values(data)
        with self.lock:
            if brand not in self.brands:raise ValueError('Choose a saved community.')
            self.production['brand_voices'][brand]=values;self.save()
        return values

    def creative_brief(self,data,kit,action):
        from creative16 import brand_copy,compose,voice_values
        brand=data.get('brand')
        with self.lock:
            if brand not in self.brands:raise ValueError('Choose a saved community.')
            profile=copy.deepcopy(self.brands[brand]);voice=copy.deepcopy(self.production['brand_voices'].get(brand,voice_values({})))
        if not self.ai_lock.acquire(blocking=False):raise ValueError('Another local writing task is running.')
        try:return (brand_copy if action=='brand-copy' else compose)(profile,kit,voice,data)
        finally:self.ai_lock.release()

    def video_understand(self,data):
        from video17 import understand
        if data.get('confirm') is not True:raise ValueError('Confirm local analysis.')
        with self.lock:src=self.asset_path(data.get('asset'))
        if not src or src.stat().st_size>MAX_VIDEO:raise ValueError('Choose an available MP4 under 100 MiB.')
        model=data.get('vision_model','')
        if not isinstance(model,str):raise ValueError('Invalid vision model.')
        if not self.ai_lock.acquire(blocking=False):raise ValueError('Another local AI task is running.')
        if not self.montage_lock.acquire(blocking=False):
            self.ai_lock.release();raise ValueError('Another media task is running.')
        try:
            result=understand(src,data.get('length',15),model,data.get('local_only_confirm'))
            return self.save_production('video_reviews',dict(result,asset=data['asset']))
        finally:self.montage_lock.release();self.ai_lock.release()

    def campaign_package(self,data,kit,create=False,queue_id=None):
        from campaign17 import values,destination_copy,make_drafts
        from creative16 import voice_values
        from production import make_script
        from promo_auto import render
        from video17 import understand,render_variants
        if data.get('confirm') is not True:raise ValueError('Confirm local creative production.')
        vals=values(data,create);brand=data.get('brand');asset=data.get('asset','')
        with self.lock:
            if brand not in self.brands:raise ValueError('Choose a saved community.')
            profile=copy.deepcopy(self.brands[brand]);voice=copy.deepcopy(self.production['brand_voices'].get(brand,voice_values({})))
            src=self.asset_path(asset)
            if asset and (not src or src.stat().st_size>MAX_VIDEO):raise ValueError('Choose an available MP4 under 100 MiB.')
            synthetic=bool(src and (asset.startswith('g:') or any(a.get('synthetic') for a in self.assets if 'u:'+a['id']==asset)))
        if not self.ai_lock.acquire(blocking=False):raise ValueError('Another local AI task is running.')
        if not self.montage_lock.acquire(blocking=False):
            self.ai_lock.release();raise ValueError('Another media task is running.')
        bid=new_id();archive=self.exports/('creative-'+bid+'.zip');tmp=archive.with_suffix('.part');installed=[];entries=[];drafts=[]
        try:
            with tempfile.TemporaryDirectory(dir=self.uploads) as work:
                folder=Path(work)
                if not src:
                    # A complete silent kinetic promo; fit protects the composed text from cropping.
                    script=make_script(profile,vals['topic'],vals['facts'],vals['cta'],vals['model'])
                    src,_,_,_,_=render(script,{'preset':'launch','aspect':'wide','animation':'slide','transition':'cut','mode':'silent'},folder)
                    vals['reframe']='fit'
                analysis=understand(src,vals['length'],vals['vision_model'],data.get('local_only_confirm'))
                if not asset:
                    analysis['selected']={'start':0,'end':analysis['duration'],'scene_changes':None,'audio_activity':None,'score':None}
                    analysis['edit_samples']=analysis['samples']
                    analysis['thumbnail_time']=max(analysis['samples'],key=lambda f:f['quality'])['time']
                copies=destination_copy(profile,kit,voice,brand,vals)
                color=(kit.get('colors') or ['#37DAEA'])[min(1,len(kit.get('colors') or ['#37DAEA'])-1)]
                rendered=render_variants(src,analysis,vals['reframe'],vals['topic'],color,folder)
                variants={};thumbs={}
                with zipfile.ZipFile(tmp,'w',zipfile.ZIP_STORED) as z:
                    for aspect,(video,thumb) in rendered.items():
                        nid=new_id();dest=self.uploads/(nid+'.mp4');thumbdest=self.exports/('thumbnail-'+nid+'.png')
                        z.write(video,aspect+'.mp4');z.write(thumb,aspect+'.png')
                        video.replace(dest);installed.append(dest);thumb.replace(thumbdest);installed.append(thumbdest)
                        entries.append({'id':nid,'name':vals['topic']+' · '+aspect,'size':dest.stat().st_size,'created':time.time(),'synthetic':synthetic,'type':'Smart campaign MP4'})
                        variants[aspect]='u:'+nid;thumbs[aspect]='/creative-thumb/'+nid+'.png'
                    with self.lock:
                        if self.brands.get(brand)!=profile:raise ValueError('Community changed during production. Retry with the updated profile.')
                        if create:
                            drafts=make_drafts(vals,brand,profile,copies,variants,self.brands)
                            if len(self.posts)+len(drafts)>5000:raise ValueError('Draft history limit reached.')
                            for p in drafts:p['synthetic']=synthetic
                    manifest={'queue_id':queue_id,'topic':vals['topic'],'analysis':analysis,'reframe':vals['reframe'],'platforms':copies,'variants':variants,'thumbnails':thumbs,'draft_count':len(drafts),'group':drafts[0]['group_id'] if drafts else None}
                    z.writestr('manifest.json',json.dumps(manifest,ensure_ascii=False,indent=2))
                    for platform,p in copies.items():z.writestr('captions/'+platform+'.txt','\n\n---\n\n'.join(v['title']+'\n'+v['caption'] for v in p['variants']))
                tmp.replace(archive)
                result=dict(manifest,url='/creative-batch/'+bid+'.zip')
                with self.lock:
                    if self.brands.get(brand)!=profile or len(self.posts)+len(drafts)>5000:raise ValueError('Community or draft history changed. Retry.')
                    old=self.production['campaign_packages'];self.assets.extend(entries);self.posts.extend(drafts)
                    try:self.save_production('campaign_packages',result)
                    except Exception:
                        self.assets=[a for a in self.assets if a not in entries];self.posts=[p for p in self.posts if p not in drafts];self.production['campaign_packages']=old;raise
            return result
        except Exception:
            for f in installed:f.unlink(missing_ok=True)
            archive.unlink(missing_ok=True);raise
        finally:tmp.unlink(missing_ok=True);self.montage_lock.release();self.ai_lock.release()

    def highlights(self,data):
        from clip_intelligence import render_highlights
        if data.get('confirm') is not True:raise ValueError('Confirm local highlight extraction.')
        asset=data.get('asset')
        with self.lock:
            src=self.asset_path(asset)
            synthetic=bool(src and (asset.startswith('g:') or any(a.get('synthetic') for a in self.assets if 'u:'+a['id']==asset)))
        if not src or src.stat().st_size>MAX_VIDEO:raise ValueError('Choose an available MP4 under 100 MiB.')
        if not self.montage_lock.acquire(blocking=False):raise ValueError('Another media edit is running.')
        bid=new_id();archive=self.exports/('creative-'+bid+'.zip');tmp=archive.with_suffix('.part');installed=[];entries=[]
        try:
            with tempfile.TemporaryDirectory(dir=self.uploads) as work:
                result,paths=render_highlights(src,work,data.get('count'),data.get('length'))
                with zipfile.ZipFile(tmp,'w',zipfile.ZIP_STORED) as z:
                    for i,(clip,path) in enumerate(zip(result['highlights'],paths),1):
                        nid=new_id();dest=self.uploads/(nid+'.mp4')
                        z.write(path,f'highlight-{i}.mp4');path.replace(dest);installed.append(dest);clip['asset']='u:'+nid
                        entries.append({'id':nid,'name':f'Highlight {i} · {clip["start"]:.1f}s','size':dest.stat().st_size,'created':time.time(),'synthetic':synthetic,'type':'Highlight MP4'})
                    z.writestr('manifest.json',json.dumps(result,indent=2))
                tmp.replace(archive)
                with self.lock:
                    self.assets.extend(entries)
                    try:self.save()
                    except Exception:self.assets=[a for a in self.assets if a not in entries];raise
            return dict(result,url='/creative-batch/'+bid+'.zip')
        except Exception:
            for f in installed:f.unlink(missing_ok=True)
            archive.unlink(missing_ok=True);raise
        finally:tmp.unlink(missing_ok=True);self.montage_lock.release()

    def animated_captions(self,data):
        from clip_intelligence import parse_srt,animate_subtitles
        if data.get('confirm') is not True:raise ValueError('Confirm local subtitle rendering.')
        asset=data.get('asset')
        with self.lock:
            src=self.asset_path(asset)
            synthetic=bool(src and (asset.startswith('g:') or any(a.get('synthetic') for a in self.assets if 'u:'+a['id']==asset)))
        if not src or src.stat().st_size>MAX_VIDEO:raise ValueError('Choose an available MP4 under 100 MiB.')
        cues=parse_srt(data.get('srt'))
        if not self.montage_lock.acquire(blocking=False):raise ValueError('Another media edit is running.')
        nid=new_id();dest=self.uploads/(nid+'.mp4')
        try:
            with tempfile.TemporaryDirectory(dir=self.uploads) as work:
                out=Path(work)/'captioned.mp4';animate_subtitles(src,cues,data.get('style'),data.get('color'),work,out)
                if not out.is_file() or not 0<out.stat().st_size<=MAX_VIDEO:raise ValueError('Captioned video exceeds 100 MiB or is empty.')
                out.replace(dest)
            entry={'id':nid,'name':'Animated subtitles','size':dest.stat().st_size,'created':time.time(),'synthetic':synthetic,'type':'Captioned MP4'}
            with self.lock:
                self.assets.append(entry)
                try:self.save()
                except Exception:self.assets.remove(entry);raise
            return {'asset':'u:'+nid,'cues':len(cues),'style':data.get('style')}
        except Exception:dest.unlink(missing_ok=True);raise
        finally:self.montage_lock.release()

    def auto_produce(self,data):
        from production import make_script
        from promo_auto import render
        if data.get('confirm') is not True:raise ValueError('Confirm local video production.')
        with self.lock:profile=dict(self.brands[data.get('brand')])
        model=data.get('model','')
        if model and data.get('local_only_confirm') is not True:raise ValueError('Confirm Ollama cloud features are disabled.')
        if not self.ai_lock.acquire(blocking=False):raise ValueError('Another local writing task is running.')
        try:script=make_script(profile,data.get('topic'),data.get('facts'),data.get('cta'),model)
        finally:self.ai_lock.release()
        if not self.montage_lock.acquire(blocking=False):raise ValueError('Another media edit is running.')
        nid=new_id();dest=self.uploads/(nid+'.mp4');subsfile=self.narrations/(nid+'.srt');voicefile=self.narrations/(nid+'.wav')
        try:
            with tempfile.TemporaryDirectory(dir=self.uploads) as tmp:
                out,wav,subs,cues,duration=render(script,data,tmp)
                if not out.is_file() or not 0<out.stat().st_size<=MAX_VIDEO:raise ValueError('Automatic video exceeds 100 MiB or is empty.')
                out.replace(dest);subs.replace(subsfile)
                if wav:wav.replace(voicefile)
            result={'asset':'u:'+nid,'srt':'/narration/'+nid+'.srt','wav':'/narration/'+nid+'.wav' if wav else None,'cues':cues,'duration':duration,'script':script,'title':script['title']}
            entry={'id':nid,'name':script['title']+' automatic promo','size':dest.stat().st_size,'created':time.time(),'synthetic':bool(wav),'type':'Automatic promo MP4'}
            with self.lock:
                old=self.production['auto_videos'];self.assets.append(entry)
                try:self.save_production('auto_videos',result)
                except Exception:self.assets.remove(entry);self.production['auto_videos']=old;raise
            return result
        except Exception:
            for f in (dest,subsfile,voicefile):f.unlink(missing_ok=True)
            raise
        finally:self.montage_lock.release()

    def transcribe_video(self,data):
        from speech_to_text import transcribe
        if data.get('confirm') is not True:raise ValueError('Confirm local speech recognition.')
        with self.lock:src=self.asset_path(data.get('asset'))
        if not src or src.stat().st_size>MAX_VIDEO:raise ValueError('Choose an available MP4 under 100 MiB.')
        if not self.montage_lock.acquire(blocking=False):raise ValueError('Another media edit is running.')
        nid=new_id();dest=self.narrations/(nid+'.srt')
        try:
            with tempfile.TemporaryDirectory(dir=self.narrations) as tmp:
                path,raw=transcribe(src,tmp,self.studio.root);path.replace(dest)
            return self.save_production('transcripts',{'asset':data['asset'],'srt':'/narration/'+nid+'.srt','text':raw})
        except Exception:dest.unlink(missing_ok=True);raise
        finally:self.montage_lock.release()

    def resize_all(self,data):
        from promo_auto import resize_batch
        if data.get('confirm') is not True:raise ValueError('Confirm local multi-format rendering.')
        asset=data.get('asset')
        with self.lock:
            src=self.asset_path(asset)
            synthetic=bool(src and (asset.startswith('g:') or any(a.get('synthetic') for a in self.assets if 'u:'+a['id']==asset)))
        if not src or src.stat().st_size>MAX_VIDEO:raise ValueError('Choose an available MP4 under 100 MiB.')
        if not self.montage_lock.acquire(blocking=False):raise ValueError('Another media edit is running.')
        bid=new_id();archive=self.exports/('creative-'+bid+'.zip');tmp=archive.with_suffix('.part');installed=[];entries=[]
        try:
            with tempfile.TemporaryDirectory(dir=self.uploads) as work:
                rendered=resize_batch(src,work);variants={}
                with zipfile.ZipFile(tmp,'w',zipfile.ZIP_STORED) as z:
                    for aspect,path in rendered.items():
                        nid=new_id();dest=self.uploads/(nid+'.mp4')
                        z.write(path,aspect+'.mp4');path.replace(dest);installed.append(dest)
                        entries.append({'id':nid,'name':aspect.title()+' resized video','size':dest.stat().st_size,'created':time.time(),'synthetic':synthetic,'type':'Resized MP4'})
                        variants[aspect]='u:'+nid
                    z.writestr('manifest.json',json.dumps({'source':asset,'variants':variants},indent=2))
                tmp.replace(archive)
                with self.lock:
                    self.assets.extend(entries)
                    try:self.save()
                    except Exception:self.assets=[a for a in self.assets if a not in entries];raise
            return {'url':'/creative-batch/'+bid+'.zip','variants':variants}
        except Exception:
            for f in installed:f.unlink(missing_ok=True)
            archive.unlink(missing_ok=True);raise
        finally:tmp.unlink(missing_ok=True);self.montage_lock.release()

    def creative_batches(self):
        result=[]
        for path in self.exports.glob('creative-*.zip'):
            match=re.fullmatch(r'creative-([0-9a-f]{32})\.zip',path.name)
            if not match or not path.is_file():continue
            try:stat=path.stat()
            except OSError:continue
            result.append({'id':match.group(1),'url':'/creative-batch/'+match.group(1)+'.zip','created':stat.st_mtime,'size':stat.st_size})
        return sorted(result,key=lambda r:r['created'],reverse=True)[:30]

    def bulk_creatives(self,data):
        from bulk_creative import batch_values,render_batch
        values=batch_values(data)
        if data.get('confirm') is not True:raise ValueError('Confirm local batch rendering.')
        if not self.montage_lock.acquire(blocking=False):raise ValueError('Another media edit is running.')
        bid=new_id();archive=self.exports/('creative-'+bid+'.zip');tmp=archive.with_suffix('.part');installed=[]
        try:
            with tempfile.TemporaryDirectory(dir=self.uploads) as work:
                rendered=render_batch(values,work);assets=[]
                with zipfile.ZipFile(tmp,'w',zipfile.ZIP_STORED) as z:
                    for n,(d,video,thumb) in enumerate(rendered,1):
                        nid=new_id();entry={'id':nid,'name':d['title'],'size':video.stat().st_size,'created':time.time(),'synthetic':False,'type':'Batch template MP4'}
                        z.write(video,f'{n:02d}/promo.mp4');z.write(thumb,f'{n:02d}/thumbnail.png')
                        dest=self.uploads/(nid+'.mp4');video.replace(dest);installed.append(dest);assets.append(entry)
                    z.writestr('manifest.json',json.dumps({'variants':[dict(v,asset='u:'+a['id']) for v,a in zip(values,assets)]},ensure_ascii=False,indent=2))
                tmp.replace(archive)
                with self.lock:
                    self.assets.extend(assets)
                    try:self.save()
                    except Exception:
                        self.assets=[a for a in self.assets if a not in assets];raise
            return {'id':bid,'url':'/creative-batch/'+bid+'.zip','assets':['u:'+a['id'] for a in assets],'count':len(assets)}
        except Exception:
            for path in installed:path.unlink(missing_ok=True)
            archive.unlink(missing_ok=True);raise
        finally:tmp.unlink(missing_ok=True);self.montage_lock.release()

    def effect_video(self,data):
        from effects import apply_effect,FILTERS
        asset=data.get('asset');style=data.get('style')
        if not isinstance(style,str) or style not in FILTERS:raise ValueError('Invalid effect.')
        with self.lock:
            src=self.asset_path(asset)
            synthetic=bool(src and (asset.startswith('g:') or any(a.get('synthetic') for a in self.assets if 'u:'+a['id']==asset)))
        if not src or src.stat().st_size>MAX_VIDEO:raise ValueError('Choose a saved MP4 under 100 MiB.')
        if not self.montage_lock.acquire(blocking=False):raise ValueError('Another media edit is running.')
        nid=new_id();dest=self.uploads/(nid+'.mp4')
        try:
            with tempfile.TemporaryDirectory(dir=self.uploads) as tmp:
                out=Path(tmp)/'effect.mp4';apply_effect(src,out,style)
                if not out.is_file() or not 0<out.stat().st_size<=MAX_VIDEO:raise ValueError('Effect output exceeds 100 MiB or is empty.')
                out.replace(dest)
            with self.lock:
                self.assets.append({'id':nid,'name':style.title()+' effect','type':'Effect MP4','size':dest.stat().st_size,'created':time.time(),'synthetic':synthetic});self.save()
            return 'u:'+nid
        finally:self.montage_lock.release()

    def branded_video(self,data):
        from templates import validate_template
        from branding import bookends
        values=validate_template(data);asset=data.get('asset')
        with self.lock:
            src=self.asset_path(asset)
            synthetic=bool(src and (asset.startswith('g:') or any(a.get('synthetic') for a in self.assets if 'u:'+a['id']==asset)))
        if not src or src.stat().st_size>MAX_VIDEO:raise ValueError('Choose an available MP4 under 100 MiB.')
        if not self.montage_lock.acquire(blocking=False):raise ValueError('Another media edit is running.')
        nid=new_id();dest=self.uploads/(nid+'.mp4')
        try:
            with tempfile.TemporaryDirectory(dir=self.uploads) as work:
                folder=Path(work);out=folder/'branded.mp4'
                bookends(src,folder,out,dict(values,placement=data.get('placement')))
                if not out.is_file() or not 0<out.stat().st_size<=MAX_VIDEO:raise ValueError('Branded video exceeds 100 MiB or is empty.')
                out.replace(dest)
            with self.lock:
                self.assets.append({'id':nid,'name':values['title']+' · branded','size':dest.stat().st_size,'created':time.time(),'synthetic':synthetic,'type':'Branded MP4'});self.save()
            return 'u:'+nid
        finally:self.montage_lock.release()

    def narration(self,data):
        from narration import synthesize,mux
        mode=data.get('mode')
        if mode not in ('wav','video'):raise ValueError('Choose narration WAV or video.')
        src=None
        if mode=='video':
            with self.lock:src=self.asset_path(data.get('asset'))
            if not src or src.stat().st_size>MAX_VIDEO:raise ValueError('Choose an available MP4 under 100 MiB.')
        if not self.montage_lock.acquire(blocking=False):raise ValueError('Another media edit is in progress.')
        nid=new_id();voicefile=self.narrations/(nid+'.wav')
        try:
            with tempfile.TemporaryDirectory(dir=self.narrations) as temp:
                wav=Path(temp)/'voice.wav';duration=synthesize(data,wav)
                if mode=='wav':wav.replace(voicefile);return {'url':'/narration/'+nid+'.wav','duration':duration}
                out=Path(temp)/'video.mp4';mux(src,wav,out,duration)
                if not out.is_file() or not 0<out.stat().st_size<=MAX_VIDEO:raise ValueError('Narrated video exceeds 100 MiB.')
                dest=self.uploads/(nid+'.mp4');out.replace(dest)
                with self.lock:self.assets.append({'id':nid,'name':'Narrated promo','size':dest.stat().st_size,'created':time.time(),'synthetic':True,'type':'Narrated MP4'});self.save()
                return {'asset':'u:'+nid,'duration':duration}
        finally:self.montage_lock.release()

    def disconnect(self,brand,platform):
        if brand not in self.brands or platform not in ('discord','youtube','bluesky','telegram','mastodon','threads','facebook','instagram','tiktok','linkedin','slack'):raise ValueError('Invalid connection.')
        with self.lock:
            # Never change an account during a confirmed in-flight attempt.
            if any(account_brand(p['brand'])==account_brand(brand) and any(t['platform']==platform and t['status']=='sending' for t in p['targets']) for p in self.posts):raise ValueError('Wait for active upload to finish.')
            self.credential_path(brand,platform).unlink(missing_ok=True)

    def asset_path(self,key):
        if not key:return None
        if not re.fullmatch(r'[gu]:[0-9a-f]{32}',key):raise ValueError('Invalid video asset.')
        type_,id=key.split(':')
        if type_=='g':
            with self.studio.lock:
                j=next((j for j in self.studio.jobs if j['id']==id and j['status']=='complete'),None)
            path=self.studio.output/(id+'.mp4') if j else None
        else:
            path=self.uploads/(id+'.mp4') if any(a['id']==id for a in self.assets) else None
        return path if path and path.is_file() else None

    def asset_list(self):
        with self.studio.lock:
            generated=[{'id':'g:'+j['id'],'name':j['prompt'][:90],'url':'/media/'+j['id']+'.mp4','type':'AI generated'} for j in self.studio.jobs if j['status']=='complete' and (self.studio.output/(j['id']+'.mp4')).is_file()]
        uploads=[{'id':'u:'+a['id'],'name':a['name'],'url':'/social-media/'+a['id']+'.mp4','type':a.get('type','Imported MP4')} for a in self.assets if (self.uploads/(a['id']+'.mp4')).is_file()]
        return generated+uploads

    def import_video(self,name,reader,length):
        if not 12<=length<=MAX_VIDEO:raise ValueError('Choose an MP4 under 100 MiB.')
        name=str(name or 'Video').replace('\\','/').rsplit('/',1)[-1][:100]
        id=new_id();tmp=self.uploads/(id+'.part');dest=self.uploads/(id+'.mp4')
        try:
            first=reader.read(min(64,length))
            if len(first)<12 or first[4:8]!=b'ftyp':raise ValueError('Expected a standard MP4 file.')
            remain=length-len(first)
            with tmp.open('wb') as f:
                f.write(first)
                while remain:
                    chunk=reader.read(min(1024*1024,remain))
                    if not chunk:raise ValueError('Incomplete upload.')
                    f.write(chunk);remain-=len(chunk)
            tmp.replace(dest)
            with self.lock:
                a={'id':id,'name':name,'size':length,'created':time.time()};self.assets.append(a);self.save()
            return 'u:'+id
        finally:tmp.unlink(missing_ok=True)

    def template_video(self,data):
        from templates import render_template,validate_template
        values=validate_template(data)
        if not self.montage_lock.acquire(blocking=False):raise ValueError('Another media edit is running.')
        nid=new_id();dest=self.uploads/(nid+'.mp4')
        try:
            with tempfile.TemporaryDirectory(dir=self.uploads) as work:
                folder=Path(work);out=folder/'promo.mp4'
                render_template(values,folder,out)
                if not out.is_file() or not 0<out.stat().st_size<=MAX_VIDEO:raise ValueError('Promo output is empty or exceeds 100 MiB.')
                out.replace(dest)
            with self.lock:
                self.assets.append({'id':nid,'name':values['title'],'size':dest.stat().st_size,'created':time.time(),'synthetic':False,'type':'Template promo'});self.save()
            return 'u:'+nid
        finally:self.montage_lock.release()

    def trim_video(self,data):
        from videoedit import trim,trim_settings
        trim_settings(data)
        asset=data.get('asset')
        with self.lock:
            src=self.asset_path(asset)
            synthetic=bool(asset and (asset.startswith('g:') or any(a.get('synthetic') for a in self.assets if 'u:'+a['id']==asset)))
        if not src or src.stat().st_size>MAX_VIDEO:raise ValueError('Choose an available MP4 under 100 MiB.')
        if not self.montage_lock.acquire(blocking=False):raise ValueError('Another media edit is in progress.')
        id=new_id();tmp=self.uploads/(id+'.part.mp4');dest=self.uploads/(id+'.mp4')
        try:
            trim(src,tmp,data)
            if not tmp.is_file() or not 0<tmp.stat().st_size<=MAX_VIDEO:raise ValueError('Trimmed video is empty or exceeds 100 MiB.')
            tmp.replace(dest)
            with self.lock:
                self.assets.append({'id':id,'name':'Trimmed promo','size':dest.stat().st_size,'created':time.time(),'synthetic':synthetic,'type':'Trimmed MP4'});self.save()
            return 'u:'+id
        finally:tmp.unlink(missing_ok=True);self.montage_lock.release()

    def reformat(self,asset,aspect):
        """Create a separate padded video asset; never overwrite the source."""
        sizes={'vertical':(1080,1920),'wide':(1920,1080),'square':(1080,1080)}
        if aspect not in sizes:raise ValueError('Choose an output aspect ratio.')
        with self.lock:src=self.asset_path(asset)
        if not src:raise ValueError('Choose an available video first.')
        if src.stat().st_size>MAX_VIDEO:raise ValueError('Input exceeds the 100 MiB media tool limit.')
        from dependencies import ffmpeg_path
        ffmpeg=ffmpeg_path()
        w,h=sizes[aspect];id=new_id();tmp=self.uploads/(id+'.part.mp4');dest=self.uploads/(id+'.mp4')
        vf=f'scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1'
        try:
            subprocess.run([ffmpeg,'-hide_banner','-loglevel','error','-y','-i',str(src),'-map','0:v:0','-map','0:a:0?','-vf',vf,'-c:v','libx264','-preset','fast','-crf','23','-pix_fmt','yuv420p','-c:a','aac','-b:a','128k','-movflags','+faststart',str(tmp)],check=True,timeout=600)
            if not tmp.is_file() or tmp.stat().st_size>MAX_VIDEO:raise ValueError('Reformatted video exceeds 100 MiB; use a shorter clip.')
            tmp.replace(dest)
            with self.lock:
                self.assets.append({'id':id,'name':f'UGN {aspect} {w}x{h}.mp4','size':dest.stat().st_size,'created':time.time(),'synthetic':asset.startswith('g:') or any(a.get('synthetic') for a in self.assets if 'u:'+a['id']==asset)})
                self.save()
            return 'u:'+id
        except (subprocess.CalledProcessError,subprocess.TimeoutExpired):raise ValueError('Video conversion failed. Check the input MP4 and local FFmpeg setup.')
        finally:tmp.unlink(missing_ok=True)
    def montage(self,data):
        """Join approved local clips, normalizing video only; source files remain unchanged."""
        assets=data.get('assets');aspect=data.get('aspect');title=data.get('title','').strip()
        sizes={'wide':(1280,720),'vertical':(720,1280),'square':(720,720)}
        if not isinstance(assets,list) or not 2<=len(assets)<=8 or any(not isinstance(a,str) for a in assets):raise ValueError('Choose 2–8 video scenes.')
        if aspect not in sizes or not title or len(title)>100:raise ValueError('Choose an aspect ratio and a title of 1–100 characters.')
        with self.lock:
            sources=[self.asset_path(a) for a in assets]
            synthetic=any(a.startswith('g:') or any(x.get('synthetic') for x in self.assets if 'u:'+x['id']==a) for a in assets)
        if any(not p or p.stat().st_size>MAX_VIDEO for p in sources):raise ValueError('Every scene must be an available MP4 under 100 MiB.')
        from dependencies import ffmpeg_path
        ffmpeg=ffmpeg_path()
        if not self.montage_lock.acquire(blocking=False):raise ValueError('Another promotional video is being assembled.')
        id=new_id();tmp=self.uploads/(id+'.part.mp4');dest=self.uploads/(id+'.mp4');w,h=sizes[aspect]
        try:
            args=[ffmpeg,'-hide_banner','-loglevel','error','-nostdin','-y','-filter_complex_threads','1'];filters=[]
            for idx,source in enumerate(sources):
                args+=['-threads','2','-t','30','-i',str(source)]
                filters.append(f'[{idx}:v:0]scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1,fps=24,format=yuv420p,setpts=PTS-STARTPTS[v{idx}]')
            filters.append(''.join(f'[v{i}]' for i in range(len(sources)))+f'concat=n={len(sources)}:v=1:a=0[out]')
            args+=['-filter_complex',';'.join(filters),'-map','[out]','-an','-c:v','libx264','-threads','2','-preset','fast','-crf','24','-pix_fmt','yuv420p','-movflags','+faststart',str(tmp)]
            subprocess.run(args,check=True,timeout=900)
            if not tmp.is_file() or not 0<tmp.stat().st_size<=MAX_VIDEO:raise ValueError('Promo output exceeds 100 MiB or is empty. Use fewer clips.')
            tmp.replace(dest)
            with self.lock:
                self.assets.append({'id':id,'name':title,'size':dest.stat().st_size,'created':time.time(),'synthetic':synthetic,'type':'Assembled promo'});self.save()
            return 'u:'+id
        except (subprocess.CalledProcessError,subprocess.TimeoutExpired):raise ValueError('Promo assembly failed. Check the clips and FFmpeg installation.') from None
        finally:tmp.unlink(missing_ok=True);self.montage_lock.release()
    def save_draft(self,payload):
        values=validate(payload,self.brands)
        with self.lock:
            if values['asset'] and not self.asset_path(values['asset']):raise ValueError('Video asset not available.')
            if any(a.get('synthetic') for a in self.assets if 'u:'+a['id']==values['asset']):values['synthetic']=True
            if payload.get('id'):
                p=self.get(payload['id'])
                if any(t['status']!='draft' for t in p['targets']):raise ValueError('Editing is allowed only for drafts. Duplicate to create a new version.')
                p.update(values)
            else:
                p={'id':new_id(),'created':time.time(),**values};self.posts.append(p)
            p['updated']=time.time();self.save();return copy.deepcopy(p)

    def brief(self,data):
        from campaigns import brief_drafts,ANGLES
        with self.lock:
            profile=copy.deepcopy(self.brands)
            created=brief_drafts(data,profile,PLATFORMS,validate)
        promo=data.get('promo')
        auto=data.get('auto_modes',False)
        if type(auto)!=bool:raise ValueError('Invalid automatic mode selection.')
        if promo is not None:
            from templates import validate_template
            if not isinstance(promo,dict):raise ValueError('Invalid promo settings.')
            promo=validate_template(promo)
        model=data.get('model','')
        if model:
            if data.get('local_only_confirm') is not True:raise ValueError('Confirm that Ollama cloud features are disabled.')
            if not self.ai_lock.acquire(blocking=False):raise ValueError('Another campaign is being written locally.')
            try:
                from writing import local_campaign
                brief={k:data[k] for k in ('topic','goal','facts','cta') if k in data}
                generated=[]
                for offset in range(0,len(created),7):generated.extend(local_campaign(profile[data['brand']],brief,ANGLES[offset:min(offset+7,len(created))],model))
                for p,g in zip(created,generated):
                    # Keep the user-approved CTA and official URLs even if the model omits them.
                    suffix='\n\n'.join(x for x in (data.get('cta',''),profile[data['brand']]['site'],profile[data['brand']]['community'],profile[data['brand']]['tags']) if x)
                    caption=g['caption'][:max(1,1800-len(suffix)-2)]+('\n\n'+suffix if suffix else '')
                    values=validate(dict(p,title=g['title'],caption=caption[:1800],prompt=g['prompt']),profile)
                    p.update(values);p['writing_source']='local AI — review required'
            finally:self.ai_lock.release()
        asset=self.template_video(promo) if promo else ''
        with self.lock:
            if self.brands.get(data['brand'])!=profile[data['brand']]:raise ValueError('Community changed while planning. Retry with the updated profile.')
            if len(self.posts)+len(created)>5000:raise ValueError('Draft history limit reached.')
            if any(p['due']<time.time()-60 for p in created):raise ValueError('Campaign start passed during writing. Choose a later time.')
            for p in created:
                if asset:p.update(asset=asset,synthetic=False)
                if auto:
                    for t in p['targets']:
                        key=t['platform'];size=self.asset_path(asset).stat().st_size if asset else 0
                        compatible=(not asset or key not in ('bluesky','mastodon','threads','linkedin','slack')) and (bool(asset) or key not in ('youtube','instagram')) and (key!='discord' or size<=8*1024*1024) and (key!='telegram' or size<=20*1024*1024)
                        if compatible and PLATFORMS[key]['auto'] and self.config(p['brand'],key):t['mode']='auto'
            self.posts.extend(created);self.save();return copy.deepcopy(created)

    def starter_campaign(self,brand):
        with self.lock:
            if brand not in self.brands:raise ValueError('Create a community first.')
            if any(p['brand']==brand and p.get('starter_group') for p in self.posts):raise ValueError('A starter campaign already exists for this community.')
            profile=self.brands[brand]
            if len(self.posts)+3>5000:raise ValueError('Draft history limit reached.')
            group=new_id();created=[]
            for i,topic in enumerate(('Meet '+profile['name'],'Community spotlight','Join the community')):
                values=template(brand,topic,self.brands)
                values.update(due=time.time()+3600+i*86400,targets=[{'platform':'discord','mode':'manual'},{'platform':'tiktok','mode':'manual'}])
                p=dict(id=new_id(),created=time.time(),updated=time.time(),group_id=group,group_name='Starter campaign',group_goal='Introduce your community',starter_group=True,**validate(values,self.brands))
                created.append(p)
            self.posts.extend(created);self.save();return copy.deepcopy(created)

    def weekly(self,start,brand=None):
        if not isinstance(start,(int,float)) or isinstance(start,bool) or not math.isfinite(start) or start<time.time()-86400:raise ValueError('Choose a valid starting time.')
        brand=brand or next(iter(self.brands),None)
        if brand not in self.brands:raise ValueError('Create and select a community profile first.')
        plan=[(brand,topic) for topic in ('Community introduction','Feature spotlight','Behind the scenes','Community discussion','Tips and highlights','Member invitation','Weekly update')]
        created=[]
        # Drafts only; no posting, render, or account interaction until review.
        for i,(brand,topic) in enumerate(plan):
            values=template(brand,topic,self.brands);values.update(due=start+i*86400,targets=[{'platform':p,'mode':'manual'} for p in ('discord','youtube','tiktok','instagram','facebook')],asset='',render=False,privacy='private',made_for_kids=False,synthetic=True)
            created.append(self.save_draft(values))
        return created

    def prepare_schedule(self,p):
        p=copy.deepcopy(p)
        if any(t['status']!='draft' for t in p['targets']):raise ValueError('Only drafts can be scheduled.')
        if p['due']<time.time()-60:raise ValueError('Choose a future time, or use the next available minute.')
        if p['asset'] and not self.asset_path(p['asset']):raise ValueError('A selected video no longer exists.')
        for t in p['targets']:
            if t['mode']=='auto':
                key=t['platform'];fingerprint=self.fingerprint(p['brand'],key)
                if not fingerprint:raise ValueError(f'Connect {PLATFORMS[key]["name"]} for this brand first.')
                if key in ('bluesky','mastodon','threads','linkedin','slack') and (p['asset'] or p['render']):raise ValueError(PLATFORMS[key]['name']+' autopublishing supports text only. Choose manual for campaigns with media.')
                if key in ('youtube','instagram') and not (p['asset'] or p['render']):raise ValueError(PLATFORMS[key]['name']+' requires a video asset or automatic generation.')
                t['account']=fingerprint
        return p

    def apply_schedule(self,prepared):
        now=time.time()
        for p in prepared:
            for t in p['targets']:t.update(status='scheduled',detail='Waiting for scheduled time')
            p['approved']=now;p['updated']=now;self.get(p['id']).update(p)
        self.save();self.wake.set()

    def schedule(self,id,confirm):
        if confirm is not True:raise ValueError('Explicit scheduling approval is required.')
        with self.lock:self.apply_schedule([self.prepare_schedule(self.get(id))])

    def media_review(self,group,asset):
        if not isinstance(group,str) or not ID.fullmatch(group):raise ValueError('Choose a campaign group.')
        if not isinstance(asset,str) or not asset:raise ValueError('Choose a video.')
        with self.lock:
            source=self.asset_path(asset)
            if not source or source.stat().st_size>MAX_VIDEO:raise ValueError('Choose an available MP4 under 100 MiB.')
            drafts=[];skipped=[]
            for p in self.posts:
                if p.get('group_id')!=group:continue
                reason=''
                if any(t['status']!='draft' for t in p['targets']):reason='Not an editable draft'
                elif p['asset'] or p['render']:reason='Existing or planned video'
                elif any(t['mode']=='auto' and (t['platform'] in ('bluesky','mastodon','threads','linkedin','slack') or t['platform']=='discord' and source.stat().st_size>8*1024*1024 or t['platform']=='telegram' and source.stat().st_size>20*1024*1024) for t in p['targets']):reason='Incompatible automatic destination'
                if reason:skipped.append({'title':p['title'],'reason':reason})
                else:drafts.append(p)
            if not drafts or len(drafts)>90:raise ValueError('No eligible empty drafts (maximum 90). Existing media and incompatible destinations are protected.')
            stat=source.stat()
            ticket=hmac.new(self.review_key,json.dumps([group,asset,stat.st_size,stat.st_mtime_ns,drafts,skipped],sort_keys=True,ensure_ascii=False).encode(),hashlib.sha256).hexdigest()
            return ticket,[{'id':p['id'],'title':p['title'],'due':p['due']} for p in drafts],skipped

    def media_attach(self,group,asset,ticket,confirm):
        if confirm is not True or not isinstance(ticket,str):raise ValueError('Review and approve the media attachment.')
        with self.lock:
            expected,items,_=self.media_review(group,asset)
            if not hmac.compare_digest(ticket,expected):raise ValueError('Drafts or media changed. Open a new attachment review.')
            synthetic=asset.startswith('g:') or any(a.get('synthetic') for a in self.assets if 'u:'+a['id']==asset)
            for item in items:
                p=self.get(item['id']);p.update(asset=asset,render=False,updated=time.time(),synthetic=bool(p['synthetic'] or synthetic))
            self.save()
            return len(items)

    def bulk_review(self,group):
        if not isinstance(group,str) or not ID.fullmatch(group):raise ValueError('Choose a campaign group.')
        with self.lock:
            drafts=[p for p in self.posts if p.get('group_id')==group and all(t['status']=='draft' for t in p['targets'])]
            if not drafts or len(drafts)>90:raise ValueError('Choose a campaign with 1–90 remaining drafts.')
            prepared=[self.prepare_schedule(p) for p in sorted(drafts,key=lambda p:(p['due'],p['id']))]
            # Review exact content, destinations and connected account fingerprints; never expose fingerprints.
            ticket=hmac.new(self.review_key,json.dumps([prepared,[self.brands[p['brand']] for p in prepared]],sort_keys=True,ensure_ascii=False).encode(),hashlib.sha256).hexdigest()
            items=[]
            for p in prepared:
                items.append({'id':p['id'],'title':p['title'],'brand':self.brands[p['brand']]['name'],'due':p['due'],'asset':p['asset'],'render':p['render'],'prompt':p['prompt'] if p['render'] else '', 'privacy':p['privacy'],'made_for_kids':p['made_for_kids'],'synthetic':p['synthetic'],'targets':[{'platform':t['platform'],'mode':t['mode'],'caption':caption_for(p['brand'],p['caption'],t['platform'],self.brands),'destination':self.telegram_destination(p['brand']) if t['platform']=='telegram' and t['mode']=='auto' else self.text_destination(p['brand'],t['platform']) if t['platform'] in ('mastodon','threads','facebook','instagram','tiktok','linkedin','slack') and t['mode']=='auto' else ''} for t in p['targets']]})
            return ticket,items,prepared

    def bulk_schedule(self,group,ticket,confirm):
        if confirm is not True or not isinstance(ticket,str):raise ValueError('Explicit review approval is required.')
        with self.lock:
            expected,items,prepared=self.bulk_review(group)
            if not hmac.compare_digest(ticket,expected):raise ValueError('Drafts or connections changed after review. Open a new review before scheduling.')
            self.apply_schedule(prepared)
            return len(items)

    def burn_captions(self,data):
        from captions import srt
        subtitle=srt(data.get('cues'));asset=data.get('asset')
        with self.lock:
            src=self.asset_path(asset)
            synthetic=bool(src and (asset.startswith('g:') or any(a.get('synthetic') for a in self.assets if 'u:'+a['id']==asset)))
        if not src or src.stat().st_size>MAX_VIDEO:raise ValueError('Choose an available MP4 under 100 MiB.')
        from dependencies import ffmpeg_path
        ffmpeg=ffmpeg_path()
        if not self.montage_lock.acquire(blocking=False):raise ValueError('Another media edit is in progress.')
        id=new_id();dest=self.uploads/(id+'.mp4')
        try:
            with tempfile.TemporaryDirectory(dir=self.uploads) as work:
                folder=Path(work);(folder/'captions.srt').write_text(subtitle,encoding='utf-8');out=folder/'output.mp4'
                subprocess.run([ffmpeg,'-hide_banner','-loglevel','error','-nostdin','-y','-i',str(src.resolve()),'-map','0:v:0','-map','0:a:0?','-vf','subtitles=captions.srt','-c:v','libx264','-threads','2','-preset','fast','-crf','23','-pix_fmt','yuv420p','-c:a','aac','-movflags','+faststart',str(out.resolve())],cwd=folder,check=True,timeout=900)
                if not out.is_file() or not 0<out.stat().st_size<=MAX_VIDEO:raise ValueError('Edited video exceeds the 100 MiB limit.')
                out.replace(dest)
            with self.lock:self.assets.append({'id':id,'name':'Captioned promo','size':dest.stat().st_size,'created':time.time(),'synthetic':synthetic,'type':'Captioned MP4'});self.save()
            return 'u:'+id
        except (subprocess.CalledProcessError,subprocess.TimeoutExpired):raise ValueError('Subtitle rendering failed. Your FFmpeg build needs libass; SRT download remains available.') from None
        finally:self.montage_lock.release()

    def cancel(self,id):
        with self.lock:
            p=self.get(id)
            if any(t['status']=='sending' for t in p['targets']):raise ValueError('Upload in progress. Wait for confirmation.')
            for t in p['targets']:
                if t['status'] in ('scheduled','waiting_media','manual_ready','needs_review','failed'):t.update(status='cancelled',detail='Cancelled by owner')
            self.save()
    def duplicate(self,id):
        with self.lock:
            p=copy.deepcopy(self.get(id))
            p['targets']=[{'platform':t['platform'],'mode':t['mode']} for t in p['targets']]
            p['due']=max(p['due'],time.time()+3600)
            p.pop('id');p['render']=p.get('render',False) and not p.get('asset')
            return self.save_draft(p)
    def mark_manual(self,id,platform):
        with self.lock:
            t=next((x for x in self.get(id)['targets'] if x['platform']==platform),None)
            if not t or t['mode']!='manual' or t['status'] not in ('manual_ready','scheduled','waiting_media'):raise ValueError('Destination is not eligible for manual confirmation.')
            t.update(status='published_manual',detail='Marked posted by owner',finished=time.time());self.save()
    def delete_draft(self,id):
        with self.lock:
            p=self.get(id)
            if any(t['status']!='draft' for t in p['targets']):raise ValueError('Only drafts can be deleted.')
            self.posts.remove(p);self.save()

    def snapshot(self):
        with self.lock:
            posts=copy.deepcopy(self.posts)
            for p in posts:
                for t in p['targets']:t.pop('account',None)
            return {'brands':copy.deepcopy(self.brands),'platforms':PLATFORMS,'posts':posts,'assets':self.asset_list(),'connections':self.connections(),'telegram_destinations':{b:self.telegram_destination(b) for b in self.brands},'text_destinations':{b:{k:self.text_destination(b,k) for k in ('mastodon','threads','facebook','instagram','tiktok','linkedin','slack')} for b in self.brands},'engine_available':self.studio.enabled}

    def export(self,id,platform):
        with self.lock:
            p=copy.deepcopy(self.get(id))
            if platform not in ('all',*PLATFORMS):raise ValueError('Invalid destination.')
            if platform!='all' and not any(t['platform']==platform for t in p['targets']):raise ValueError('Destination is not selected.')
            path=self.asset_path(p['asset'])
            if p['render'] and not path:raise ValueError('The generated clip is not ready yet.')
            target=self.exports/f'{id}-{platform}.zip';tmp=target.with_suffix('.tmp')
            with zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED) as z:
                for t in p['targets']:
                    key=t['platform']
                    if platform=='all' or platform==key:
                        z.writestr(key+'/caption.txt',caption_for(p['brand'],p['caption'],key,self.brands))
                        z.writestr(key+'/title.txt',p['title'])
                        z.writestr(key+'/instructions.txt',f'Open {PLATFORMS[key]["url"]}\nReview and publish the supplied caption and video. Respect platform rules.\n')
                if path:z.write(path,'video.mp4')
                z.writestr('campaign.txt',p['title']+'\n'+self.brands[p['brand']]['name']+'\n'+dt.datetime.fromtimestamp(p['due'],dt.timezone.utc).isoformat())
            tmp.replace(target);return target
    def update_render(self,p):
        if not p['render'] or p['asset'] or p.get('render_stage')=='failed':return
        if not self.studio.enabled:
            p.update(render_stage='waiting_engine',render_detail='Start the manager with the video engine to render.');return
        if p.get('render_job_id'):
            with self.studio.lock:
                j=next((j for j in self.studio.jobs if j['id']==p['render_job_id']),None)
            if not j or j['status'] in ('failed','cancelled'):
                p.update(render_stage='failed',render_detail='Video render failed or was cancelled. Review the Video Lab.');return
            if j['status']=='complete':
                p.update(asset='g:'+j['id'],render_stage='complete',render_detail='Generated video attached')
            else:p.update(render_stage=j['status'],render_detail=j.get('stage','Video generation queued'))
            return
        # Queue one short vertical Draft, immediately after scheduling; no background repeat.
        p.update(render_stage='submitting',render_detail='Submitting video generation');self.save()
        try:
            j=self.studio.submit({'prompt':p['prompt'],'model':'t2v','preset':'draft','aspect':'vertical','frames':33,'steps':20})
            p.update(render_job_id=j['id'],render_stage='queued',render_detail='Video queued')
        except Exception as e:p.update(render_stage='failed',render_detail=str(e)[:300])
    def tick(self,now=None):
        now=time.time() if now is None else now;chosen=None
        with self.lock:
            before=json.dumps(self.posts,sort_keys=True)
            for p in self.posts:
                active=[t for t in p['targets'] if t['status'] in ('scheduled','waiting_media')]
                if not active:continue
                if now>p['due']+86400:
                    for t in active:t.update(status='needs_review',detail='More than 24 hours late; edit or duplicate after review.')
                    continue
                self.update_render(p)
                if now<p['due']:continue
                media=self.asset_path(p['asset'])
                for t in active:
                    if (p['render'] or p['asset']) and not media:
                        t.update(status='waiting_media',detail='Waiting for video asset; check Video Lab.')
                        if p.get('render_stage')=='failed':t.update(status='failed',detail=p['render_detail'])
                        continue
                    if t['mode']=='manual':
                        t.update(status='manual_ready',detail='Ready to export and publish manually');continue
                    if chosen:continue
                    key=t['platform'];cfg=self.config(p['brand'],key)
                    if not cfg or self.fingerprint(p['brand'],key)!=t.get('account'):
                        t.update(status='needs_review',detail='Account connection changed or removed; review and create a new schedule.');continue
                    if key in ('youtube','instagram') and not media:
                        t.update(status='failed',detail=PLATFORMS[key]['name']+' requires a video.');continue
                    t.update(status='sending',detail='Uploading via official API',attempted=now);chosen=(p,t,cfg,media)
            if before!=json.dumps(self.posts,sort_keys=True):self.save()
        if chosen:
            p,t,cfg,media=chosen;key=t['platform'];caption=caption_for(p['brand'],p['caption'],key,self.brands)
            try:
                if key=='discord':receipt=discord_publish(cfg['webhook'],caption,media)
                elif key=='bluesky':receipt=bluesky_publish(cfg,caption,media)
                elif key=='telegram':receipt=telegram_publish(cfg,caption,media)
                elif key=='mastodon':receipt=mastodon_publish(cfg,caption,media)
                elif key=='threads':receipt=threads_publish(cfg,caption,media)
                elif key=='facebook':receipt=facebook_publish(cfg,p,caption,media)
                elif key=='instagram':receipt=instagram_publish(cfg,p,caption,media)
                elif key=='linkedin':receipt=linkedin_publish(cfg,caption,media)
                elif key=='slack':receipt=slack_publish(cfg,caption,media)
                else:receipt=youtube_publish(cfg,p,caption,media)
                update={'status':'published','receipt':receipt,'detail':receipt['detail'],'finished':time.time()}
            except PublishRejected as e:update={'status':'failed','detail':str(e),'finished':time.time()}
            except PublishUncertain as e:update={'status':'needs_review','detail':str(e),'finished':time.time()}
            except Exception:update={'status':'needs_review','detail':'Unexpected upload response. Check the destination before attempting again.','finished':time.time()}
            with self.lock:t.update(update);self.save()
            return True
        return False
    def run(self):
        while not self.stop:
            try:sent=self.tick()
            except Exception:sent=False
            if sent:time.sleep(10)
            else:self.wake.wait(3);self.wake.clear()
