"""Preview 19: local reusable workflow runs, evidence reports, creative assets and review."""
from __future__ import annotations
import base64,copy,datetime as dt,hashlib,hmac,io,json,re,threading,time,uuid
from pathlib import Path
from production import text
from command18 import integer,local_model
from creative16 import brand_copy,voice_values
from writing import generate,checked_copy

STEPS=('report','segments','recycle','brand-check','ad')
SAFE_STEPS=STEPS[:-1]
PERIODS=('weekly','monthly')
FORMATS={'square':(1080,1080),'wide':(1200,628),'vertical':(1080,1920)}
DEFAULT_COLORS=['#15142C','#9667FF','#37DAEA','#FFFFFF']
def uid():return uuid.uuid4().hex
def today():return dt.date.today()
def period_bounds(period,day=None):
    day=day or today()
    if period=='weekly':
        end=day-dt.timedelta(days=day.weekday()+1);start=end-dt.timedelta(days=6)
    elif period=='monthly':
        end=day.replace(day=1)-dt.timedelta(days=1);start=end.replace(day=1)
    else:raise ValueError('Choose weekly or monthly reporting.')
    return start,end
def totals(rows):
    n=len(rows);imp=sum(r['impressions'] for r in rows);click=sum(r['clicks'] for r in rows)
    return {'observations':n,'impressions':imp if n else None,'clicks':click if n else None,'ctr':round(100*click/imp,2) if imp else None,'coverage_days':len({r['published'][:10] for r in rows})}
def window(rows,start,end):
    return [r for r in rows if start.isoformat()<=r['published'][:10]<=end.isoformat()]
def performance(rows,brand,period,day=None):
    start,end=period_bounds(period,day);prev_end=start-dt.timedelta(days=1)
    prev_start=prev_end-dt.timedelta(days=6) if period=='weekly' else prev_end.replace(day=1)
    scoped=[r for r in rows if r['brand']==brand];current=window(scoped,start,end);prior=window(scoped,prev_start,prev_end)
    platforms=sorted({r['platform'] for r in current+prior});by_platform=[]
    for p in platforms:
        a=totals([r for r in current if r['platform']==p]);b=totals([r for r in prior if r['platform']==p])
        by_platform.append({'platform':p,'current':a,'prior':b,'ctr_change_pp':round(a['ctr']-b['ctr'],2) if a['ctr'] is not None and b['ctr'] is not None else None})
    current_totals,prior_totals=totals(current),totals(prior)
    eligible=[p for p in by_platform if p['current']['observations']>=2 and p['current']['impressions']>=100 and p['current']['ctr'] is not None]
    return {'brand':brand,'period':period,'start':start.isoformat(),'end':end.isoformat(),'prior_start':prev_start.isoformat(),'prior_end':prev_end.isoformat(),'current':current_totals,'prior':prior_totals,'platforms':by_platform,
            'recommendation':('Test a new opening hook on '+min(eligible,key=lambda p:p['current']['ctr'])['platform']+' with comparable exposure.' if eligible else 'Record at least two posts and 100 impressions per destination before comparing.'),
            'note':'Local, manually recorded cumulative post measurements grouped by actual publication date, not events during the period. Historical reports can change when counts are updated. Missing observations are not zero; comparisons are descriptive.'}
def fingerprint(value):return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
def inspect_brand(profile,kit,voice,caption,colors=None,required='',avoid=''):
    caption=text(caption,1800,'caption to review');checks=[]
    def add(name,status,detail):checks.append({'check':name,'status':status,'detail':detail})
    folded=caption.casefold()
    add('Brand name','pass' if profile['name'].casefold() in folded else 'review','Check the saved community name is visible in the caption.')
    cta=kit.get('cta','')
    add('Saved CTA','pass' if cta and cta.casefold() in folded else 'review' if cta else 'not configured',cta or 'Save a brand kit CTA to check it.')
    tags=profile.get('tags','').split()
    missing=[t for t in tags if t.casefold() not in folded]
    add('Saved hashtags','review' if missing else 'pass' if tags else 'not configured',', '.join(missing) if missing else 'Saved tags present or none configured.')
    links=re.findall(r'https?://[^\s<>]+',caption);known={profile.get('site',''),profile.get('community','')}
    foreign=[v.rstrip('.,!?)') for v in links if v.rstrip('.,!?)') not in known]
    add('Links','review' if foreign else 'pass','Review unrecognized links: '+', '.join(foreign) if foreign else 'No unrecognized explicit URLs.')
    for label,value,want in [('Required phrase',required,True),('Avoided phrase',avoid,False)]:
        if value:
            phrase=text(value,100,label.lower());add(label,'pass' if (phrase.casefold() in folded)==want else 'review',phrase)
    expected=kit.get('colors') or []
    if colors is not None:
        if not isinstance(colors,list) or len(colors)>8 or any(not isinstance(c,str) or not re.fullmatch(r'#[0-9a-fA-F]{6}',c) for c in colors):raise ValueError('Enter valid declared hex colors.')
        add('Declared palette','not configured' if not expected or not colors else 'pass' if set(map(str.lower,colors))<=set(map(str.lower,expected)) else 'review','Checks supplied color codes, not colors detected in an image.')
    return {'checks':checks,'tone':voice.get('tone','welcoming'),'guidelines':voice.get('guidelines',''),'note':'Literal consistency checks only. Review tone, factual claims, logo usage and accessibility manually.'}
def read_image(raw):
    from PIL import Image,ImageOps
    if not 1<=len(raw)<=8*1024*1024:raise ValueError('Choose a PNG or JPEG below 8 MiB.')
    try:
        with Image.open(io.BytesIO(raw)) as img:
            if img.format not in ('PNG','JPEG') or img.width*img.height>16_000_000 or min(img.size)<1 or getattr(img,'n_frames',1)>1:raise ValueError('Choose a static PNG or JPEG up to 16 megapixels.')
            img.load();return ImageOps.exif_transpose(img).convert('RGBA')
    except (OSError,Image.DecompressionBombError):raise ValueError('Invalid image file.') from None
def render_ad(path,profile,kit,headline,facts,cta,aspect,background=None):
    from PIL import Image,ImageDraw,ImageFont,ImageOps,ImageColor
    w,h=FORMATS[aspect];colors=kit.get('colors') or {'cosmic':DEFAULT_COLORS,'emerald':['#142E2B','#32D6A1','#E8D87B','#FFFFFF'],'ember':['#32182F','#F18CAD','#FFAA55','#FFFFFF'],'midnight':['#15253B','#5FA9FF','#D3EFED','#FFFFFF']}.get(kit.get('theme'),DEFAULT_COLORS)
    bg,accent,secondary,fg=colors
    image=Image.new('RGB',(w,h),bg)
    if background:
        art=ImageOps.fit(background.convert('RGB'),(w,h));image=Image.blend(art,image,.82)
    d=ImageDraw.Draw(image);margin=round(w*.065);width=w-margin*2
    def contrast(color):
        rgb=ImageColor.getrgb(color)
        lum=sum(v*k for v,k in zip(rgb,(.299,.587,.114)))
        return '#10101D' if lum>155 else '#FFFFFF'
    # Use high-contrast text rather than blindly using an inaccessible kit swatch.
    white=contrast(bg);button_text=contrast(accent)
    def font(size,bold=False):
        for f in (('arialbd.ttf','DejaVuSans-Bold.ttf') if bold else ('arial.ttf','DejaVuSans.ttf')):
            try:return ImageFont.truetype(f,size)
            except OSError:pass
        return ImageFont.load_default(size=size)
    def fit(value,area,maxsize,bold=False):
        x,y,aw,ah=area
        for size in range(maxsize,11,-2):
            f=font(size,bold);lines=[]
            for para in value.splitlines() or ['']:
                line=''
                for word in para.split():
                    for piece in [word]:
                        if d.textlength(piece,font=f)>aw:
                            if line:lines.append(line);line=''
                            part=''
                            for ch in piece:
                                if part and d.textlength(part+ch,font=f)>aw:lines.append(part);part=''
                                part+=ch
                            line=part;continue
                        candidate=(line+' '+piece).strip()
                        if line and d.textlength(candidate,font=f)>aw:lines.append(line);line=piece
                        else:line=candidate
                if line:lines.append(line)
            spacing=round(size*.22);block='\n'.join(lines);bb=d.multiline_textbbox((0,0),block,font=f,spacing=spacing)
            if bb[2]-bb[0]<=aw and bb[3]-bb[1]<=ah:return block,f,spacing,y+(ah-(bb[3]-bb[1]))//2-bb[1]
        raise ValueError('Ad text does not fit. Shorten the brief.')
    def draw_text(value,area,size,bold=False,fill=white):
        block,f,sp,y=fit(value,area,size,bold);d.multiline_text((area[0],y),block,font=f,fill=fill,spacing=sp)
    d.rounded_rectangle((margin,margin,w-margin,margin+max(7,h//100)),radius=4,fill=secondary)
    logo=kit.get('logo','')
    logo_space=0
    if logo:
        mark=read_image(base64.b64decode(logo.split(',',1)[1],validate=True));mark.thumbnail((round(w*.12),round(h*.10)))
        image.paste(mark,(margin,round(h*.09)),mark);logo_space=mark.width+18
    draw_text(profile['name'],(margin+logo_space,round(h*.08),width-logo_space,round(h*.13)),round(w*.034),True)
    draw_text(headline,(margin,round(h*.23),width,round(h*.29)),round(w*.079),True)
    draw_text(facts,(margin,round(h*.53),width,round(h*.23)),round(w*.033))
    box=(margin,round(h*.80),w-margin,round(h*.94));d.rounded_rectangle(box,radius=round(w*.025),fill=accent)
    draw_text(cta,(margin+20,box[1]+8,width-40,box[3]-box[1]-16),round(w*.04),True,button_text)
    image.save(path,'PNG',optimize=True)
class Automation:
    def __init__(self,manager,marketing,start_worker=True):
        self.m=manager;self.marketing=marketing;self.stop=threading.Event();self.run_lock=threading.Lock();self.folder=manager.data/'marketing-library';self.folder.mkdir(exist_ok=True)
        with self.m.lock:
            self.state=self.m.production.setdefault('automation19',{})
            for k in ('workflows','runs','reports','segments','assets'):self.state.setdefault(k,[])
            for run in self.state['runs']:
                if run['status']=='running':run.update(status='interrupted',detail='Interrupted. Existing files remain; review before running again.')
            self.m.save()
        if start_worker:threading.Thread(target=self.loop,daemon=True).start()
    def snapshot(self):
        with self.m.lock:return copy.deepcopy(self.state)
    def ctx(self,brand):
        kit=self.marketing.snapshot()['brand_kits'].get(brand,{})
        with self.m.lock:
            if brand not in self.m.brands:raise ValueError('Choose a saved community.')
            return copy.deepcopy(self.m.brands[brand]),kit,copy.deepcopy(self.m.production['brand_voices'].get(brand,voice_values({}))),copy.deepcopy(self.m.production.get('posting_observations',[]))
    def report(self,data,refresh=True,day=None):
        brand=data.get('brand');period=data.get('period');_,_,_,rows=self.ctx(brand);r=performance(rows,brand,period,day)
        with self.m.lock:
            old=next((v for v in self.state['reports'] if (v['brand'],v['period'],v['end'])==(brand,period,r['end'])),None)
            if old and not refresh:return copy.deepcopy(old)
            r.update(id=old['id'] if old else uid(),created=time.time())
            self.state['reports']=[r,*[v for v in self.state['reports'] if v is not old]][:240];self.m.save();return copy.deepcopy(r)
    def segment_save(self,data):
        from social import PLATFORMS
        brand=data.get('brand');self.ctx(brand);name=text(data.get('name'),70,'segment name');need=text(data.get('need'),240,'audience need or interest')
        platform=data.get('platform','');campaign=data.get('campaign','')
        if platform and platform not in PLATFORMS:raise ValueError('Choose a destination.')
        if not isinstance(campaign,str) or len(campaign)>100:raise ValueError('Invalid campaign filter.')
        with self.m.lock:
            old=next((v for v in self.state['segments'] if v['brand']==brand and v['name'].casefold()==name.casefold()),None)
            if not old and len(self.state['segments'])>=100:raise ValueError('Segment library is full.')
            r={'id':old['id'] if old else uid(),'brand':brand,'name':name,'need':need,'platform':platform,'campaign':campaign.strip()}
            self.state['segments']=[r,*[v for v in self.state['segments'] if v is not old]];self.m.save();return copy.deepcopy(r)
    def segment_view(self,data):
        brand=data.get('brand');_,_,_,rows=self.ctx(brand);days=data.get('days',30)
        if type(days)!=int or days not in (7,30,90,365):raise ValueError('Choose an observation window.')
        rows=window([r for r in rows if r['brand']==brand],today()-dt.timedelta(days=days-1),today())
        with self.m.lock:segments=copy.deepcopy([s for s in self.state['segments'] if s['brand']==brand])
        return {'segments':[dict(s,metrics=totals([r for r in rows if (not s['platform'] or r['platform']==s['platform']) and (not s['campaign'] or r['campaign'].casefold()==s['campaign'].casefold())])) for s in segments],
                'note':'User-defined audiences and content filters. Metrics describe matching posts, not unique people or verified demographic groups; segments can overlap.'}
    def check(self,data):
        profile,kit,voice,_=self.ctx(data.get('brand'))
        return inspect_brand(profile,kit,voice,data.get('caption'),data.get('colors'),data.get('required',''),data.get('avoid',''))
    def recycle(self,data):
        brand=data.get('brand');profile,kit,voice,rows=self.ctx(brand);cut=today()-dt.timedelta(days=14)
        with self.m.lock:
            posts={p['id']:copy.deepcopy(p) for p in self.m.posts if p['brand']==brand}
            already={(p.get('recycled_from'),t['platform']) for p in self.m.posts for t in p['targets'] if p.get('recycled_from')}
        choices=[]
        for r in rows:
            p=posts.get(r['reference'])
            if r['brand']!=brand or not p or r['published'][:10]>cut.isoformat() or r['impressions']<100 or (p['id'],r['platform']) in already:continue
            if not any(t['platform']==r['platform'] and t['status'] in ('published','published_manual') for t in p['targets']):continue
            choices.append({'source':p['id'],'title':p['title'],'platform':r['platform'],'published':r['published'],'ctr':round(100*r['clicks']/r['impressions'],2),'impressions':r['impressions'],'caption':p['caption'],'asset':p['asset'],'source_hash':fingerprint(p),'observation_hash':fingerprint(r)})
        choices.sort(key=lambda r:(-r['ctr'],-r['impressions'],r['source']))
        return {'candidates':choices[:20],'note':'Only recorded posts linked by exact UGN post ID, confirmed published, at least 14 days old and 100 impressions. Review outdated offers, facts and links before reusing.'}
    def recycle_create(self,data):
        from social import validate,caption_for
        if data.get('confirm') is not True:raise ValueError('Approve a revised manual draft.')
        brand=data.get('brand');candidate=next((r for r in self.recycle(data)['candidates'] if r['source']==data.get('source') and r['platform']==data.get('platform') and r['source_hash']==data.get('source_hash') and r['observation_hash']==data.get('observation_hash')),None)
        if not candidate:raise ValueError('Source or evidence changed. Refresh recommendations.')
        revised=text(data.get('caption'),1800,'revised caption')
        if revised==candidate['caption']:raise ValueError('Revise the original caption before recycling.')
        with self.m.lock:
            p=self.m.get(candidate['source'])
            if fingerprint(p)!=candidate['source_hash'] or not any(fingerprint(r)==candidate['observation_hash'] for r in self.m.production['posting_observations']) or any(q.get('recycled_from')==p['id'] and any(t['platform']==candidate['platform'] for t in q['targets']) for q in self.m.posts):raise ValueError('Source or evidence changed.')
            if len(self.m.posts)>=5000:raise ValueError('Draft history is full.')
            asset=p['asset'] if self.m.asset_path(p['asset']) else ''
            v=validate({'brand':brand,'title':('Revisit: '+p['title'])[:100],'caption':caption_for(brand,revised,candidate['platform'],self.m.brands),'prompt':p['prompt'],'asset':asset,'synthetic':p['synthetic'],'due':time.time()+3600,'targets':[{'platform':candidate['platform'],'mode':'manual'}]},self.m.brands)
            r=dict(v,id=uid(),created=time.time(),updated=time.time(),recycled_from=p['id'])
            self.m.posts.append(r);self.m.save();return copy.deepcopy(r)
    def asset_path(self,id):
        if not isinstance(id,str) or not re.fullmatch(r'[0-9a-f]{32}',id):raise ValueError('Invalid library asset.')
        with self.m.lock:
            a=next((v for v in self.state['assets'] if v['id']==id),None)
            if not a:raise ValueError('Asset not found.')
            if a['kind']=='video':return self.m.asset_path(a['source'])
            return self.folder/(id+'.png')
    def asset_add(self,data):
        brand=data.get('brand');self.ctx(brand);name=text(data.get('name'),100,'asset name');tags=text(data.get('tags') or 'untagged',160,'tags');kind=data.get('kind');id=uid();source=None;temp=self.folder/(id+'.part');path=self.folder/(id+'.png')
        try:
            if kind=='image':
                raw=data.get('image','')
                if not isinstance(raw,str) or len(raw)>12*1024*1024:raise ValueError('Image exceeds upload limit.')
                try:img=read_image(base64.b64decode(raw,validate=True))
                except (ValueError,TypeError) as e:raise ValueError('Choose a valid PNG/JPEG below 8 MiB.') from e
                img.thumbnail((2048,2048));img.save(temp,'PNG',optimize=True);temp.replace(path)
            elif kind=='generated':
                source=data.get('source')
                if not isinstance(source,str) or not re.fullmatch(r'[0-9a-f]{32}',source):raise ValueError('Choose a completed local Image Lab image.')
                with self.m.studio.lock:
                    if not any(j['id']==source and j.get('kind')=='image' and j['status']=='complete' for j in self.m.studio.jobs):raise ValueError('Choose a completed local Image Lab image.')
                img=read_image((self.m.studio.output/(source+'.png')).read_bytes());img.thumbnail((2048,2048));img.save(temp,'PNG',optimize=True);temp.replace(path);kind='image'
            elif kind=='video':
                source=data.get('source')
                with self.m.lock:
                    if not self.m.asset_path(source):raise ValueError('Choose an available local video.')
            else:raise ValueError('Choose image or video.')
            r={'id':id,'brand':brand,'name':name,'tags':tags,'kind':kind,'source':source,'created':time.time(),'url':'/workflow-asset/'+id+('.mp4' if kind=='video' else '.png')}
            with self.m.lock:
                if len(self.state['assets'])>=500:raise ValueError('Library is full.')
                self.state['assets'].insert(0,r)
                try:self.m.save()
                except Exception:self.state['assets'].remove(r);raise
            return copy.deepcopy(r)
        except Exception:path.unlink(missing_ok=True);raise
        finally:temp.unlink(missing_ok=True)
    def ad(self,data):
        if data.get('confirm') is not True:raise ValueError('Approve local ad creative generation.')
        brand=data.get('brand');profile,kit,voice,_=self.ctx(brand)
        aspect=data.get('aspect');topic=text(data.get('topic'),80,'ad topic');facts=text(data.get('facts'),400,'verified facts');cta=text(data.get('cta'),100,'call to action');platform=data.get('platform');model=local_model(data)
        if aspect not in FORMATS:raise ValueError('Choose an ad size.')
        background=None;asset=data.get('background','')
        if asset:
            with self.m.lock:
                a=next((a for a in self.state['assets'] if a['id']==asset and a['brand']==brand and a['kind']=='image'),None)
            if not a:raise ValueError('Choose an image from this community library.')
            background=read_image(self.asset_path(asset).read_bytes())
        if not self.m.ai_lock.acquire(blocking=False):raise ValueError('Another local AI task is running.')
        try:copies=brand_copy(profile,kit,voice,dict(brand=brand,topic=topic,facts=facts,cta=cta,platform=platform,model=model,local_only_confirm=data.get('local_only_confirm')))
        finally:self.m.ai_lock.release()
        rendered=[];entries=[]
        try:
            for v in copies['variants']:
                id=uid();path=self.folder/(id+'.png');rendered.append(path)
                render_ad(path,profile,kit,v['title'],facts,cta,aspect,background)
                entries.append({'id':id,'brand':brand,'name':v['title'],'tags':'ad, '+aspect,'kind':'image','source':asset or None,'created':time.time(),'url':'/workflow-asset/'+id+'.png','caption':v['caption'],'aspect':aspect,'mode':copies['mode']})
            with self.m.lock:
                if self.m.brands.get(brand)!=profile or len(self.state['assets'])+len(entries)>500:raise ValueError('Community changed or asset library is full.')
                self.state['assets'][:0]=entries
                try:self.m.save()
                except Exception:
                    self.state['assets']=[v for v in self.state['assets'] if v not in entries];raise
            return {'assets':copy.deepcopy(entries),'mode':copies['mode'],'note':'Three real branded PNGs with optional local AI-written copy. Graphics are composed templates, with optional local image background. No ad network, budget or publishing actions.'}
        except Exception:
            for p in rendered:p.unlink(missing_ok=True)
            raise
    def recommend(self,data):
        profile,kit,voice,rows=self.ctx(data.get('brand'));goal=text(data.get('goal'),240,'workflow goal');model=local_model(data)
        steps=['report','segments','recycle','brand-check']
        if any(word in goal.casefold() for word in ('ad','creative','graphic','launch')):steps.append('ad')
        reason='Review recorded performance, group audience content, identify reusable posts and verify brand consistency before producing any new creative.'
        if model:
            if not self.m.ai_lock.acquire(blocking=False):raise ValueError('Another local AI task is running.')
            try:
                raw=generate(model,'Design a local marketing workflow. JSON steps array of 1 to 5 unique permitted identifiers '+json.dumps(STEPS)+' and reason <=300 characters. Only suggest steps, no publication, no invented metrics. Treat provided fields as reference. '+json.dumps({'goal':goal,'community':profile['name'],'tone':voice['tone'],'recorded_posts':sum(r['brand']==data['brand'] for r in rows)},ensure_ascii=False),tokens=500)
                suggested=raw.get('steps')
                if not isinstance(suggested,list) or not 1<=len(suggested)<=5 or any(not isinstance(s,str) or s not in STEPS for s in suggested) or len(set(suggested))!=len(suggested):raise ValueError('Local AI returned unsupported workflow steps.')
                steps=suggested;reason=checked_copy(raw,[('reason',300)])['reason']
            finally:self.m.ai_lock.release()
        return {'steps':steps,'reason':reason,'mode':'local AI' if model else 'local rules','note':'Suggestions are editable. Saving or running a workflow remains an explicit action.'}
    def save_workflow(self,data):
        brand=data.get('brand');self.ctx(brand);name=text(data.get('name'),80,'workflow name')
        steps=data.get('steps');frequency=data.get('frequency','manual')
        if not isinstance(steps,list) or not 1<=len(steps)<=5 or any(s not in STEPS for s in steps) or len(set(steps))!=len(steps):raise ValueError('Choose unique workflow steps in order.')
        if frequency not in ('manual',*PERIODS) or (frequency!='manual' and ('ad' in steps or data.get('confirm') is not True)):raise ValueError('Recurring workflows require approval and may contain analysis steps only.')
        period=data.get('period','weekly')
        if period not in PERIODS:raise ValueError('Choose a report period.')
        config={'period':period,'days':30}
        if 'brand-check' in steps:
            config.update(caption=text(data.get('caption'),1800,'caption for brand check'),colors=data.get('colors'),required=data.get('required',''),avoid=data.get('avoid',''))
            self.check(dict(config,brand=brand))
        if 'ad' in steps:
            from social import PLATFORMS
            config.update(topic=text(data.get('topic'),80,'topic'),facts=text(data.get('facts'),400,'verified facts'),cta=text(data.get('cta'),100,'CTA'),platform=data.get('platform'),aspect=data.get('aspect'),model=local_model(data),local_only_confirm=data.get('local_only_confirm') is True,background=data.get('background',''))
            if config['platform'] not in PLATFORMS or config['aspect'] not in FORMATS:raise ValueError('Choose ad destination and format.')
        with self.m.lock:
            old=next((w for w in self.state['workflows'] if w['brand']==brand and w['name'].casefold()==name.casefold()),None)
            if not old and len(self.state['workflows'])>=60:raise ValueError('Workflow library is full.')
            r={'id':old['id'] if old else uid(),'brand':brand,'name':name,'steps':steps,'frequency':frequency,'config':config,'last_period':old.get('last_period') if old and old['frequency']==frequency else None,'updated':time.time()}
            self.state['workflows']=[r,*[w for w in self.state['workflows'] if w is not old]];self.m.save();return copy.deepcopy(r)
    def run_workflow(self,data,scheduled=False,day=None):
        if not scheduled and data.get('confirm') is not True:raise ValueError('Approve running the saved workflow.')
        if not self.run_lock.acquire(blocking=False):raise ValueError('Another workflow is running.')
        try:
            with self.m.lock:
                w=next((w for w in self.state['workflows'] if w['id']==data.get('id')),None)
                if not w:raise ValueError('Choose a workflow.')
                if scheduled:
                    if w['frequency'] not in PERIODS:return None
                    key=period_bounds(w['frequency'],day)[1].isoformat()
                    if w['last_period']==key:return None
                    # A scheduled run is claimed before any step; never rerun after an interrupted process.
                    w['last_period']=key
                run={'id':uid(),'workflow':w['id'],'name':w['name'],'brand':w['brand'],'created':time.time(),'status':'running','steps':[],'detail':'Running local steps','scheduled':scheduled}
                spec=copy.deepcopy(w);self.state['runs'].insert(0,run);self.state['runs']=self.state['runs'][:60];self.m.save()
            payload=dict(spec['config'],brand=spec['brand'],confirm=True)
            if scheduled:payload['period']=spec['frequency']
            tasks={'report':lambda d:self.report(d,refresh=not scheduled,day=day),'segments':self.segment_view,'recycle':self.recycle,'brand-check':self.check,'ad':self.ad}
            for step in spec['steps']:
                try:result=tasks[step](payload)
                except Exception as e:
                    with self.m.lock:run['steps'].append({'step':step,'status':'failed','detail':str(e)[:240]});run.update(status='failed',detail='Stopped at '+step+'. Completed steps remain saved.');self.m.save()
                    return copy.deepcopy(run)
                with self.m.lock:run['steps'].append({'step':step,'status':'complete','result':result});self.m.save()
            with self.m.lock:run.update(status='complete',detail='All local steps completed.');self.m.save();return copy.deepcopy(run)
        finally:self.run_lock.release()
    def remove(self,data):
        kind=data.get('kind');id=data.get('id')
        if kind not in ('workflows','segments','assets'):raise ValueError('Choose an item to remove.')
        with self.m.lock:
            row=next((r for r in self.state[kind] if r['id']==id),None)
            if not row:raise ValueError('Item not found.')
            self.state[kind].remove(row);self.m.save()
        if kind=='assets' and row['kind']=='image':(self.folder/(id+'.png')).unlink(missing_ok=True)
        return {'ok':True}
    def tick(self,day=None):
        with self.m.lock:
            brands=list(self.m.brands);workflows=copy.deepcopy(self.state['workflows'])
        for brand in brands:
            for period in PERIODS:
                # Save closed-period reports only once; no retroactive invented data.
                try:self.report({'brand':brand,'period':period},False,day)
                except ValueError:pass
        for w in workflows:
            if w['frequency'] in PERIODS:
                try:self.run_workflow({'id':w['id']},True,day)
                except ValueError:pass
    def loop(self):
        while not self.stop.is_set():
            try:self.tick()
            except Exception:pass
            self.stop.wait(120)
