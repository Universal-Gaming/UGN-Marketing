"""Preview 22: local evidence-driven audience, draft scheduling, variations and model inventory."""
from __future__ import annotations
import copy,datetime as dt,hashlib,hmac,json,math,statistics,time,uuid,threading,shutil,tempfile,subprocess
from pathlib import Path
from automation19 import window,render_ad
from strategy21 import expanded_totals
from command18 import slots,local_model
from production import text
from social import PLATFORMS,validate,MAX_VIDEO
from writing import generate,checked_copy,local_campaign
from control20 import whole
from templates import SIZES

ANGLES=('Discover','Practical guide','Community spotlight','Behind the scenes','Frequently asked question','Invitation')
LIMITS={'x':280,'bluesky':300,'threads':500,'mastodon':500,'telegram':1024}
LAYOUTS={'launch':('Introducing','What to expect','Next step'),'event':('Save the date','Event details','Get involved'),'guide':('Start here','What you need to know','Try it yourself'),'spotlight':('Community spotlight','Why it matters','Join the conversation')}
def uid():return uuid.uuid4().hex
def token(key,value):return hmac.new(key,json.dumps(value,sort_keys=True,ensure_ascii=False).encode(),hashlib.sha256).hexdigest()
def confirm_token(key,value,supplied):
    if not isinstance(supplied,str) or not hmac.compare_digest(token(key,value),supplied):raise ValueError('Preview changed or expired. Review again.')
def filtered(rows,brand,days,campaign='',platform=''):
    if not isinstance(campaign,str) or len(campaign)>100 or (platform and platform not in PLATFORMS):raise ValueError('Choose valid filters.')
    end=dt.date.today();start=end-dt.timedelta(days=days-1)
    return window([r for r in rows if r['brand']==brand and (not campaign or r['campaign'].casefold()==campaign.casefold()) and (not platform or r['platform']==platform)],start,end)
def quantile(vals,q):
    vals=sorted(vals);i=(len(vals)-1)*q;lo=math.floor(i);hi=math.ceil(i)
    return vals[lo]+(vals[hi]-vals[lo])*(i-lo)
def forecast(rows,count):
    n=len(rows);days=len({r['published'][:10] for r in rows});out={'observations':n,'publication_days':days,'planned_posts':count,'scenarios':None,'note':'Historical per-post scenarios (25th percentile, mean, 75th percentile) multiplied by planned posts. Not a confidence interval, prediction of unique people, or guarantee. Assumes comparable creative, distribution and measurement maturity.'}
    if n<8 or days<4 or sum(r['impressions'] for r in rows)<100:
        out['note']='Insufficient evidence: need at least 8 measured posts across 4 dates and 100 total impressions. '+out['note'];return out
    out['scenarios']={}
    for k in ('impressions','clicks','engagements','conversions'):
        vals=[r[k] for r in rows if r.get(k) is not None]
        if len(vals)!=n:out['scenarios'][k]=None;continue
        mean=statistics.mean(vals);lo=quantile(vals,.25);hi=quantile(vals,.75)
        out['scenarios'][k]={'low':round(count*min(lo,mean)),'baseline':round(count*mean),'high':round(count*max(hi,mean))}
    return out

def schedule_rows(posts,rows,brand,platform,zone,count,start):
    eligible=[b for b in slots(rows,brand,zone,platform)['slots'] if b['eligible']]
    chosen=sorted([p for p in posts if p['brand']==brand and len(p['targets'])==1 and p['targets'][0]['platform']==platform and p['targets'][0]['status']=='draft'],key=lambda p:(p['due'],p['id']))[:count]
    if not chosen:raise ValueError('No single-destination drafts for that community and platform.')
    selected={p['id'] for p in chosen}
    busy={dt.datetime.fromtimestamp(p['due']).date() for p in posts if p['id'] not in selected and p['brand']==brand and any(t['platform']==platform and t['status'] not in ('cancelled','failed','published','published_manual') for t in p['targets'])}
    result=[];day=start
    for p in chosen:
        # Strongest measured window on an eligible weekday; otherwise a marked exploratory slot.
        # Use the next available measured weekday within 7 days, otherwise an exploratory noon.
        candidates=[]
        for delta in range(7):
            d=day+dt.timedelta(days=delta)
            if d in busy:continue
            for b in eligible:
                if b['weekday']==d.weekday():candidates.append((d,b));break
        if candidates:
            d,b=min(candidates,key=lambda item:item[0]);hour=b['hour'];label=b['label'];source='measured';evidence={k:b[k] for k in ('observations','impressions','clicks','ctr')}
        else:
            d=day
            while d in busy:d+=dt.timedelta(days=1)
            hour=12;label='12:00 exploratory slot';source='exploration';evidence=None
        local=dt.datetime.combine(d,dt.time(hour));due=local.timestamp()
        if dt.datetime.fromtimestamp(due)!=local:raise ValueError('Local time is not valid across a clock change. Choose another start date.')
        result.append({'id':p['id'],'title':p['title'],'due':due,'local':local.isoformat(timespec='minutes'),'source':source,'label':label,'evidence':evidence})
        busy.add(d);day=d+dt.timedelta(days=1)
    return result

def variant_values(profile,data):
    topic=text(data.get('topic'),70,'topic');facts=text(data.get('facts'),400,'verified facts');cta=text(data.get('cta'),100,'call to action')
    platform=data.get('platform');n=whole(data.get('count',3),2,6,'variation count')
    if platform not in PLATFORMS:raise ValueError('Choose one destination.')
    model=local_model(data);angles=ANGLES[:n]
    if model:
        copies=local_campaign(profile,{'topic':topic,'facts':facts,'cta':cta,'goal':'Create distinct, factual editorial test variants'},angles,model)
    else:
        copies=[{'title':(a+': '+topic)[:100],'caption':a+': '+topic+'. '+facts,'prompt':profile.get('prompt','')} for a in angles]
    suffix='\n\n'.join(x for x in (cta,profile.get('site'),profile.get('community')) if x)
    limit=LIMITS.get(platform,1800)
    out=[]
    for a,c in zip(angles,copies):
        caption=c['caption'].strip()
        if len(caption)+len(suffix)+2>limit:raise ValueError('Brief and links exceed destination length. Shorten the brief or select another destination.')
        out.append({'angle':a,'title':c['title'],'caption':caption+'\n\n'+suffix,'prompt':c['prompt']})
    if len({v['caption'].casefold() for v in out})!=n:raise ValueError('Variations are identical. Try a different brief or use templates.')
    return out,('local AI' if model else 'offline templates')

def template_values(data):
    layout=data.get('layout');aspect=data.get('aspect');transition=data.get('transition')
    if layout not in LAYOUTS or aspect not in SIZES or transition not in ('cut','fade'):raise ValueError('Choose a layout, aspect and transition.')
    return {'layout':layout,'aspect':aspect,'transition':transition,'seconds':whole(data.get('seconds',3),2,8,'seconds per scene'),'name':text(data.get('name'),70,'template name'),'title':text(data.get('title'),80,'title'),'detail':text(data.get('detail'),180,'verified details'),'cta':text(data.get('cta'),100,'CTA')}

def render_advanced(spec,profile,kit,folder):
    from dependencies import ffmpeg_path
    from PIL import Image,ImageDraw,ImageOps
    folder=Path(folder);w,h=SIZES[spec['aspect']];seconds=spec['seconds'];labels=LAYOUTS[spec['layout']]
    cards=[(spec['title'],spec['detail'],labels[0]),(labels[1],spec['detail'],spec['title']),(labels[2],spec['title'],spec['cta'])]
    ff=ffmpeg_path();args=[ff,'-hide_banner','-loglevel','error','-nostdin','-y'];filters=[]
    for i,(headline,facts,cta) in enumerate(cards):
        path=folder/f'card{i}.png'
        render_ad(path,profile,kit,headline,facts,cta,spec['aspect'])
        with Image.open(path) as im:
            im=ImageOps.pad(im.convert('RGB'),(w,h),color=(kit.get('colors') or ['#11142C'])[0]);d=ImageDraw.Draw(im)
            colors=kit.get('colors') or ['#11142C','#9566FF','#37DAEA','#FFFFFF']
            d.rectangle((0,h-8,w-1,h-1),fill=colors[0]);d.rectangle((0,h-8,round(w*(i+1)/3)-1,h-1),fill=colors[2]);im.save(path)
        args+=['-loop','1','-framerate','24','-t',str(seconds),'-i',str(path)]
        effect=',fade=t=in:st=0:d=0.25,fade=t=out:st='+str(seconds-.25)+':d=0.25' if spec['transition']=='fade' else ''
        filters.append(f'[{i}:v]scale={w}:{h},setsar=1,format=yuv420p{effect}[v{i}]')
    filters.append('[v0][v1][v2]concat=n=3:v=1:a=0[out]')
    target=folder/'promo.mp4'
    try:subprocess.run(args+['-filter_complex_threads','1','-filter_complex',';'.join(filters),'-map','[out]','-an','-c:v','libx264','-threads','2','-preset','fast','-crf','23','-pix_fmt','yuv420p','-movflags','+faststart',str(target)],check=True,timeout=180)
    except (OSError,subprocess.SubprocessError):raise ValueError('Video template render failed. Check FFmpeg installation.') from None
    return target

class GrowthStudio:
    def __init__(self,manager,marketing,command,automation,controller,strategy):
        self.m=manager;self.marketing=marketing;self.command=command;self.automation=automation;self.controller=controller;self.strategy=strategy
        with self.m.lock:
            self.state=self.m.production.setdefault('growth22',{'templates':[],'renders':[]});self.state.setdefault('used_variants',[]);self.m.save()
        self.verify_state={'status':'idle','files':[]}
    def ctx(self,data):
        brand=data.get('brand');profile,kit,voice,rows,posts=self.controller.ctx(brand);days=whole(data.get('days',30),7,365,'lookback')
        return profile,kit,filtered(rows,brand,days,data.get('campaign',''),data.get('platform','')),posts
    def audience(self,data):
        profile,kit,rows,posts=self.ctx(data);brand=data['brand'];platforms=[{'platform':k,'metrics':expanded_totals([r for r in rows if r['platform']==k])} for k in sorted({r['platform'] for r in rows})]
        with self.m.lock:segments=copy.deepcopy([s for s in self.automation.state['segments'] if s['brand']==brand])
        for s in segments:s['metrics']=expanded_totals([r for r in rows if (not s['platform'] or r['platform']==s['platform']) and (not s['campaign'] or r['campaign'].casefold()==s['campaign'].casefold())])
        ideas=['Test one distinct hook per declared audience interest; measure comparable posts.','Record engagement and conversion coverage before comparing segments.']
        model=local_model(data)
        if model:
            out=generate(model,'Return JSON ideas array of two concise test recommendations (<=240 characters each). Use only aggregate measured post metrics and user-declared segment needs. Do not infer demographics, identities, causal claims or sensitive traits. '+json.dumps({'community':profile['name'],'platforms':platforms,'segments':segments[:30]},ensure_ascii=False),tokens=700)
            ideas=out.get('ideas')
            if not isinstance(ideas,list) or len(ideas)!=2 or any(not isinstance(i,str) or not 1<=len(i.strip())<=240 for i in ideas):raise ValueError('Local model returned invalid audience ideas.')
        return {'total':expanded_totals(rows),'platforms':platforms,'segments':segments,'ideas':ideas,'mode':'local AI' if model else 'offline evidence rules','note':'Aggregate post performance and self-defined interests, not demographic profiling, unique people or causal comparisons. Segments may overlap.'}
    def forecast(self,data):
        _,_,rows,_=self.ctx(data);return forecast(rows,whole(data.get('count',10),1,90,'planned posts'))
    def schedule_preview(self,data):
        brand=data.get('brand');platform=data.get('platform');zone=text(data.get('zone'),100,'local time zone')
        if platform not in PLATFORMS:raise ValueError('Choose one destination.')
        count=whole(data.get('count',7),1,30,'draft count')
        try:start=dt.date.fromisoformat(data.get('start',''))
        except (TypeError,ValueError):raise ValueError('Choose a valid start date.') from None
        today=dt.date.today()
        if not today<start<=today+dt.timedelta(days=90):raise ValueError('Choose a date within the next 90 days, starting tomorrow.')
        with self.m.lock:
            if brand not in self.m.brands:raise ValueError('Choose a community.')
            rows=filtered(self.m.production['posting_observations'],brand,whole(data.get('days',30),7,365,'lookback'),data.get('campaign',''),platform);posts=[p for p in self.m.posts if p['brand']==brand];items=schedule_rows(posts,rows,brand,platform,zone,count,start)
            key={'brand':brand,'platform':platform,'zone':zone,'items':items,'posts':posts,'evidence':rows}
            return {'items':items,'ticket':token(self.m.review_key,key),'note':'Draft dates only in the PC local clock. One post per destination per day; measured slots use the selected time-zone label. Unmeasured noon slots are exploratory, not optimal.'}
    def schedule_apply(self,data):
        if data.get('confirm') is not True:raise ValueError('Review and confirm proposed draft dates.')
        with self.m.lock:
            p=self.schedule_preview(data)
            if not isinstance(data.get('ticket'),str) or not hmac.compare_digest(p['ticket'],data['ticket']):raise ValueError('Drafts or evidence changed. Preview again.')
            originals=copy.deepcopy(self.m.posts)
            try:
                for i in p['items']:self.m.get(i['id']).update(due=i['due'],updated=time.time())
                self.m.save()
            except Exception:self.m.posts=originals;raise
        return {'count':len(p['items'])}
    def variations(self,data):
        brand=data.get('brand');profile,_,_,_=self.ctx(data)
        if not self.m.ai_lock.acquire(blocking=False):raise ValueError('Another writing job is running.')
        try:items,mode=variant_values(profile,data)
        finally:self.m.ai_lock.release()
        pack={'brand':brand,'platform':data['platform'],'items':items,'mode':mode}
        return {**pack,'ticket':token(self.m.review_key,[pack,profile]),'note':'Review every variant and verified facts before creating drafts. No publishing.'}
    def variants_apply(self,data):
        if data.get('confirm') is not True:raise ValueError('Review and confirm variants.')
        pack=data.get('pack')
        if not isinstance(pack,dict) or set(pack)!= {'brand','platform','items','mode'}:raise ValueError('Invalid reviewed pack.')
        brand=pack['brand']
        with self.m.lock:
            if brand not in self.m.brands:raise ValueError('Choose a community.')
            confirm_token(self.m.review_key,[pack,self.m.brands[brand]],data.get('ticket'))
            if data['ticket'] in self.state['used_variants']:raise ValueError('This reviewed pack has already created drafts.')
            if len(self.m.posts)+len(pack['items'])>5000:raise ValueError('Draft history limit reached.')
            group=uid();created=[]
            for i,v in enumerate(pack['items']):
                values=validate(dict(brand=brand,title=v['title'],caption=v['caption'],prompt=v['prompt'],targets=[{'platform':pack['platform'],'mode':'manual'}],due=time.time()+3600+i*86400,synthetic=False),self.m.brands)
                created.append(dict(values,id=uid(),created=time.time(),updated=time.time(),group_id=group,group_name='Creative variants',variation=v['angle'],writing_source=pack['mode']))
            self.m.posts.extend(created);old=self.state['used_variants'];self.state['used_variants']=[data['ticket'],*old][:5000]
            try:self.m.save()
            except Exception:del self.m.posts[-len(created):];self.state['used_variants']=old;raise
            return {'count':len(created),'group':group}
    def template_save(self,data):
        brand=data.get('brand');self.ctx(data);spec=template_values(data)
        with self.m.lock:
            old=next((x for x in self.state['templates'] if x['brand']==brand and x['name'].casefold()==spec['name'].casefold()),None)
            if not old and len(self.state['templates'])>=60:raise ValueError('Template library is full.')
            row=dict(spec,id=old['id'] if old else uid(),brand=brand)
            self.state['templates']=[row,*[x for x in self.state['templates'] if x is not old]];self.m.save();return row
    def template_render(self,data):
        if data.get('confirm') is not True:raise ValueError('Confirm offline video rendering.')
        brand=data.get('brand');profile,kit,_,_=self.ctx(data)
        with self.m.lock:
            spec=next((copy.deepcopy(x) for x in self.state['templates'] if x['brand']==brand and x['id']==data.get('id')),None)
        if not spec:raise ValueError('Choose a saved template.')
        if not self.m.montage_lock.acquire(blocking=False):raise ValueError('Another media edit is running.')
        nid=uid();dest=self.m.uploads/(nid+'.mp4')
        try:
            with tempfile.TemporaryDirectory(dir=self.m.uploads) as temp:
                out=render_advanced(spec,profile,kit,temp)
                if not 0<out.stat().st_size<=MAX_VIDEO:raise ValueError('Rendered video exceeds size limit.')
                out.replace(dest)
            result={'asset':'u:'+nid,'brand':brand,'template':spec['id'],'title':spec['title'],'duration':spec['seconds']*3,'url':'/social-media/'+nid+'.mp4','created':time.time()}
            entry={'id':nid,'name':spec['title']+' advanced promo','size':dest.stat().st_size,'created':time.time(),'synthetic':False,'type':'Advanced template MP4'}
            with self.m.lock:
                self.m.assets.append(entry);old=self.state['renders'];self.state['renders']=[result,*old][:60]
                try:self.m.save()
                except Exception:self.m.assets.remove(entry);self.state['renders']=old;raise
            return result
        except Exception:dest.unlink(missing_ok=True);raise
        finally:self.m.montage_lock.release()
    def dashboard(self,data):
        brand=data.get('brand');self.ctx(data)
        with self.m.lock:
            def scoped(rows):return [copy.deepcopy(r) for r in rows if r.get('brand')==brand]
            groups={}
            for name,state in [('workflows',self.automation.state),('agents',self.controller.state),('pipelines',self.strategy.state)]:
                defs=scoped(state[name]);runs=scoped(state['runs'])
                groups[name]={'definitions':[{'id':r['id'],'name':r['name'],'frequency':r.get('frequency','manual')} for r in defs],'runs':[{'name':r.get('name',name),'status':r['status'],'detail':r.get('detail',''),'created':r.get('created')} for r in runs[:20]]}
            templates=scoped(self.state['templates']);renders=scoped(self.state['renders'])
            jobs=[{'id':r['id'],'status':r['status'],'detail':r.get('detail','')} for r in self.m.production['production_queue'] if r.get('brand',r.get('request',{}).get('brand'))==brand]
        return {'groups':groups,'queue':jobs[:50],'publishing':self.controller.dashboard(data)['status_counts'],'templates':templates,'renders':renders,'note':'Live local automation status; use Workflow Studio, Control Center and Strategy Studio to manage recurrence. No background cloud service.'}
