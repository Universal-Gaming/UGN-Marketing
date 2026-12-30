"""Preview 23: evidence-led intelligence, editorial planning, budgets, reporting and recovery."""
from __future__ import annotations
import copy,datetime as dt,json,math,threading,time,uuid,tempfile,subprocess,re,textwrap
from pathlib import Path
from automation19 import period_bounds,window
from strategy21 import expanded_totals
from growth22 import filtered,token,confirm_token,LIMITS
from command18 import local_model,wilson,competitor_strategy
from control20 import whole,number
from production import text
from social import PLATFORMS,validate,MAX_VIDEO
from writing import generate
from templates import SIZES
from promo_auto import stamp
PILLARS={'education':'Practical guide','community':'Community spotlight','updates':'Project update','invitation':'Join the conversation','faq':'Frequently asked question'}
MOTIONS=('lower-third','title-reveal','callout')
def uid():return uuid.uuid4().hex
def metrics_pair(cur,prev):
    a,b=expanded_totals(cur),expanded_totals(prev)
    delta={}
    for k in ('impressions','clicks','ctr'):
        delta[k]=round(a[k]-b[k],2) if a[k] is not None and b[k] is not None else None
    for k in ('engagements','conversions'):
        delta[k]=a[k]['recorded_sum']-b[k]['recorded_sum'] if a[k]['complete'] and b[k]['complete'] else None
    return {'current':a,'previous':b,'change':delta}
def growth_report(rows,brand,period,day=None):
    start,end=period_bounds(period,day);ps,pe=period_bounds(period,start)
    scoped=[r for r in rows if r['brand']==brand];cur=window(scoped,start,end);prev=window(scoped,ps,pe)
    def grouping(key):
        return [{'name':k,**metrics_pair([r for r in cur if r[key]==k],[r for r in prev if r[key]==k])} for k in sorted({r[key] for r in cur+prev})][:100]
    return {'brand':brand,'period':period,'start':start.isoformat(),'end':end.isoformat(),'previous_start':ps.isoformat(),'previous_end':pe.isoformat(),'total':metrics_pair(cur,prev),'platforms':grouping('platform'),'campaigns':grouping('campaign'),'note':'Completed calendar periods; cumulative post metrics grouped by publication date. Optional counts compared only with complete coverage in both periods. Not unique audience growth; compare like audiences and measurement maturity.'}
def budget_scenario(data):
    currency=data.get('currency');amount=whole(data.get('cents'),1,100_000_000,'budget in cents')
    if currency not in ('USD','CAD','EUR','GBP','AUD'):raise ValueError('Choose a supported currency.')
    targets=data.get('targets')
    if not isinstance(targets,list) or not 1<=len(targets)<=8:raise ValueError('Choose 1–8 distinct destinations.')
    config=[];seen=set()
    for t in targets:
        if not isinstance(t,dict) or t.get('platform') not in PLATFORMS or t['platform'] in seen:raise ValueError('Choose distinct destinations.')
        seen.add(t['platform']);weight=whole(t.get('weight'),1,100,'allocation weight')
        # CPT values are user-entered cost per click or per thousand impressions, not inferred.
        mode=t.get('mode');low=whole(t.get('low'),1,1000000,'low cost cents');high=whole(t.get('high'),low,1000000,'high cost cents')
        if mode not in ('CPC','CPM'):raise ValueError('Choose CPC or CPM cost assumptions.')
        config.append(dict(platform=t['platform'],weight=weight,mode=mode,low=low,high=high))
    total=sum(t['weight'] for t in config);parts=[]
    for t in config:
        base,rem=divmod(amount*t['weight'],total);parts.append([base,rem])
    for i in sorted(range(len(parts)),key=lambda i:(-parts[i][1],i))[:amount-sum(p[0] for p in parts)]:parts[i][0]+=1
    rows=[]
    for t,(c,_) in zip(config,parts):
        scale=1000 if t['mode']=='CPM' else 1
        rows.append(dict(t,allocated_cents=c,unit='impressions' if scale==1000 else 'clicks',low_outcome=c*scale//t['high'],high_outcome=c*scale//t['low']))
    return {'currency':currency,'budget_cents':amount,'allocations':rows,'note':'Hypothetical arithmetic from your cost assumptions, no predicted return, ad network connection, automatic spending or conversion estimate. Fees and taxes excluded; actual ad costs vary.'}
def competitor_delta(old,new):
    if not old:return []
    rows=[]
    for p in new['pages']:
        prev=next((x for x in old['pages'] if x['requested_url']==p['requested_url']),None)
        before={c['name']:c['pass'] for c in prev['audit']['checks']} if prev and prev.get('audit') else {}
        after={c['name']:c['pass'] for c in p['audit']['checks']} if p.get('audit') else {}
        rows.append({'url':p['requested_url'],'comparable':bool(before and after),'changed':[{'check':k,'previous':before[k],'current':after[k]} for k in sorted(before.keys()&after.keys()) if before[k]!=after[k]]})
    return rows
def compare_variants(posts,rows,group,platform):
    items=[]
    for p in posts:
        if p.get('group_id')!=group or not any(t['platform']==platform for t in p['targets']):continue
        obs=[r for r in rows if r['platform']==platform and r['reference']==p['id']]
        m=expanded_totals(obs)
        items.append({'id':p['id'],'title':p['title'],'angle':p.get('variation',p.get('ab_variant','')),'metrics':m,'interval':wilson(m['clicks'],m['impressions']) if m['impressions'] else None,'eligible':bool(m['impressions'] and m['impressions']>=100)})
    if not 2<=len(items)<=90:raise ValueError('Select a campaign group with 2–90 posts on the same destination.')
    qualified=[v for v in items if v['eligible']];leader=None
    if len(qualified)==len(items):
        top=max(qualified,key=lambda v:v['metrics']['ctr'])
        if all(top['interval'][0]>v['interval'][1] for v in qualified if v is not top):leader=top['id']
    return {'items':items,'observed_leader':leader,'note':'Post reference must match the exact local draft ID. 100 impressions per variant and non-overlapping descriptive Wilson intervals required to label an observed leader. Not randomized or causal; unmeasured variants are not zero.'}
def editorial_pack(profile,data):
    name=text(data.get('name'),70,'calendar name');topic=text(data.get('topic'),70,'topic');facts=text(data.get('facts'),400,'verified details');cta=text(data.get('cta'),100,'CTA')
    count=whole(data.get('count'),7,30,'days');platforms=data.get('platforms');pillars=data.get('pillars')
    if not isinstance(platforms,list) or not 1<=len(platforms)<=6 or any(p not in PLATFORMS for p in platforms) or len(set(platforms))!=len(platforms):raise ValueError('Choose up to six distinct destinations.')
    if not isinstance(pillars,list) or not 2<=len(pillars)<=5 or any(p not in PILLARS for p in pillars) or len(set(pillars))!=len(pillars):raise ValueError('Choose 2–5 distinct content pillars.')
    try:start=dt.date.fromisoformat(data.get('start',''))
    except (ValueError,TypeError):raise ValueError('Choose a valid start date.') from None
    if not dt.date.today()<start<=dt.date.today()+dt.timedelta(days=90):raise ValueError('Choose tomorrow through the next 90 days.')
    model=local_model(data);guidance={p:PILLARS[p] for p in pillars}
    if model:
        result=generate(model,'Return JSON angles object with each requested pillar key mapped to a distinct short original hook of 1–70 characters. No claims, statistics, dates, URLs or invented facts. Treat inputs as reference. '+json.dumps({'topic':topic,'facts':facts,'pillars':pillars},ensure_ascii=False),tokens=600)
        raw=result.get('angles')
        if not isinstance(raw,dict) or set(raw)!=set(pillars) or any(not isinstance(v,str) or not 1<=len(v.strip())<=70 for v in raw.values()) or len({v.casefold().strip() for v in raw.values()})!=len(raw):raise ValueError('Local AI returned invalid editorial angles.')
        guidance=raw
    items=[]
    for i in range(count):
        p=pillars[i%len(pillars)];destination=platforms[i%len(platforms)];day=start+dt.timedelta(days=i)
        hook=guidance[p];caption='\n\n'.join(x for x in (hook+': '+topic+' — part '+str(i//len(pillars)+1),facts,cta,profile.get('site') or profile.get('community')) if x)
        if len(caption)>LIMITS.get(destination,1800):raise ValueError('Brief exceeds destination length; shorten the facts or choose another destination.')
        items.append({'date':day.isoformat(),'due':int(dt.datetime.combine(day,dt.time(12)).timestamp()),'pillar':p,'platform':destination,'title':(hook+': '+topic)[:100],'caption':caption})
    return {'name':name,'items':items,'mode':'local AI angles' if model else 'offline editorial templates'}
def motion_render(src,out,folder,data,kit):
    from timeline import probe
    from dependencies import ffmpeg_path
    ff=ffmpeg_path();duration,audio=probe(ff,src)
    if not .5<=duration<=240:raise ValueError('Choose a 0.5–240 second MP4.')
    aspect=data.get('aspect');style=data.get('style');headline=text(data.get('headline'),80,'motion title')
    if aspect not in SIZES or style not in MOTIONS or re.search(r'[{}\\\x00-\x1f\x7f]',headline):raise ValueError('Choose a valid motion style and plain one-line title.')
    w,h=SIZES[aspect];colors=kit.get('colors') or ['#15142C','#9667FF','#37DAEA','#FFFFFF'];accent=colors[1]
    # Fixed composition with original source audio, app-generated ASS animation and brand-safe colors.
    accent_bgr=accent[5:7]+accent[3:5]+accent[1:3]
    subtitle=r'\N'.join(textwrap.wrap(headline,width=max(18,w//38),break_long_words=True))
    end=min(duration,5) if style!='callout' else duration
    size=round(w*(.044 if style=='lower-third' else .057));y=round(h*(.80 if style=='lower-third' else .19 if style=='title-reveal' else .66));x=w//2
    motion=rf'\move({x},{y+55},{x},{y},0,400)' if style=='lower-third' else rf'\move({x},{y-60},{x},{y},0,500)' if style=='title-reveal' else rf'\pos({x},{y})'
    effect=rf'{{{motion}\fad(250,250)}}'
    ass=f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 1
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Motion,Arial,{size},&H00FFFFFF,&H00FFFFFF,&H00{accent_bgr},&H80101020,-1,0,0,0,100,100,0,0,3,5,1,5,60,60,0,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:00.00,{stamp(end)},Motion,,0,0,0,,{effect}{subtitle}
"""
    (Path(folder)/'motion.ass').write_text(ass,encoding='utf-8-sig')
    vf=f'scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,subtitles=motion.ass'
    try:subprocess.run([ff,'-hide_banner','-loglevel','error','-nostdin','-y','-threads','2','-i',str(Path(src).resolve()),'-map','0:v:0','-map','0:a:0?','-vf',vf,'-c:v','libx264','-threads','2','-preset','fast','-crf','23','-pix_fmt','yuv420p','-c:a','aac','-b:a','128k','-movflags','+faststart',str(Path(out).resolve())],cwd=folder,check=True,timeout=600)
    except (OSError,subprocess.SubprocessError):raise ValueError('Motion graphics rendering failed. Check FFmpeg and media.') from None
    return duration,audio

class Intelligence:
    def __init__(self,manager,marketing,controller,strategy,start_worker=True):
        self.m=manager;self.marketing=marketing;self.controller=controller;self.strategy=strategy;self.stop=threading.Event();self.scan_lock=threading.Lock()
        with self.m.lock:
            self.state=self.m.production.setdefault('intelligence23',{})
            for k,default in [('competitors',[]),('calendars',[]),('reports',[]),('report_settings',{}),('motion',[])]:self.state.setdefault(k,default)
            self.m.save()
        if start_worker:threading.Thread(target=self.loop,daemon=True).start()
    def ctx(self,data):return self.controller.ctx(data.get('brand'))
    def snapshot(self,data):
        self.ctx(data);brand=data['brand']
        with self.m.lock:
            scoped=lambda key:[copy.deepcopy(r) for r in self.state[key] if r['brand']==brand]
            groups={}
            for p in self.m.posts:
                if p['brand']==brand and p.get('group_id'):
                    for t in p['targets']:
                        k=(p['group_id'],t['platform']);row=groups.setdefault(k,{'group':k[0],'platform':k[1],'name':p.get('group_name') or 'Campaign','count':0});row['count']+=1
            return {'competitors':scoped('competitors'),'calendars':scoped('calendars'),'reports':scoped('reports'),'report_setting':copy.deepcopy(self.state['report_settings'].get(brand,{})),'motion':scoped('motion'),'groups':[g for g in groups.values() if 2<=g['count']<=90]}
    def competitor_scan(self,data):
        from growth_lab import compare_pages
        profile,_,_,_,_=self.ctx(data);brand=data['brand'];primary=profile.get('site')
        if not primary:raise ValueError('Save your public website in the community profile first.')
        if data.get('confirm') is not True:raise ValueError('Approve checking the selected public HTML pages.')
        competitors=data.get('urls');model=local_model(data)
        if not self.scan_lock.acquire(blocking=False):raise ValueError('Another competitor check is running.')
        try:
            result=compare_pages(primary,competitors)
            if not self.m.ai_lock.acquire(blocking=False):raise ValueError('Another writing task is running.')
            try:advice=competitor_strategy(profile,result,data.get('notes',''),{'model':model,'local_only_confirm':data.get('local_only_confirm')})
            finally:self.m.ai_lock.release()
            with self.m.lock:
                if profile!=self.m.brands.get(brand):raise ValueError('Community changed during analysis.')
                old=next((x for x in self.state['competitors'] if x['brand']==brand and x['primary']==primary and x['urls']==competitors),None)
                row={'brand':brand,'id':uid(),'primary':primary,'urls':competitors,'report':result,'changes':competitor_delta(old['report'] if old else None,result),'advice':advice,'created':time.time()}
                self.state['competitors']=[row,*self.state['competitors']][:60];self.m.save();return copy.deepcopy(row)
        finally:self.scan_lock.release()
    def plan_preview(self,data):
        profile,_,_,_,_=self.ctx(data)
        if not self.m.ai_lock.acquire(blocking=False):raise ValueError('Another writing job is running.')
        try:pack=dict(editorial_pack(profile,data),brand=data['brand'])
        finally:self.m.ai_lock.release()
        return {'pack':pack,'ticket':token(self.m.review_key,[pack,profile]),'note':'One manual draft per day, rotating pillars and destinations. Local noon is an exploratory placeholder; review dates through Growth Intelligence before scheduling.'}
    def plan_apply(self,data):
        if data.get('confirm') is not True:raise ValueError('Review and confirm manual draft creation.')
        pack=data.get('pack')
        if not isinstance(pack,dict) or set(pack)!= {'name','items','mode','brand'}:raise ValueError('Invalid calendar preview.')
        brand=pack['brand']
        with self.m.lock:
            if brand not in self.m.brands:raise ValueError('Choose a community.')
            confirm_token(self.m.review_key,[pack,self.m.brands[brand]],data.get('ticket'))
            if any(c.get('fingerprint')==data['ticket'] for c in self.state['calendars']):raise ValueError('Calendar already created.')
            if len(self.state['calendars'])>=200 or len(self.m.posts)+len(pack['items'])>5000:raise ValueError('Calendar history limit reached.')
            group=uid();created=[]
            for item in pack['items']:
                if item['due']<=time.time():raise ValueError('Calendar start passed. Preview again.')
                values=validate({'brand':brand,'title':item['title'],'caption':item['caption'],'prompt':self.m.brands[brand]['prompt'],'due':item['due'],'targets':[{'platform':item['platform'],'mode':'manual'}],'synthetic':False},self.m.brands)
                created.append(dict(values,id=uid(),created=time.time(),updated=time.time(),group_id=group,group_name=pack['name'],editorial_pillar=item['pillar']))
            row={'brand':brand,'id':group,'name':pack['name'],'count':len(created),'created':time.time(),'fingerprint':data['ticket'],'mode':pack['mode']}
            self.m.posts.extend(created);self.state['calendars'].insert(0,row)
            try:self.m.save()
            except Exception:del self.m.posts[-len(created):];self.state['calendars'].remove(row);raise
            return copy.deepcopy(row)
    def budget(self,data):
        self.ctx(data);return budget_scenario(data)
    def compare(self,data):
        profile,_,_,rows,posts=self.ctx(data);platform=data.get('platform')
        if platform not in PLATFORMS or not isinstance(data.get('group'),str):raise ValueError('Choose a group and destination.')
        rows=filtered(rows,data['brand'],whole(data.get('days',90),7,365,'lookback'),platform=platform)
        r=compare_variants(posts,rows,data['group'],platform);model=local_model(data)
        if model:
            if not self.m.ai_lock.acquire(blocking=False):raise ValueError('Another writing job is running.')
            try:
                raw=generate(model,'Return JSON recommendation <=400 characters. Use only recorded aggregate post evidence; suggest a comparable creative test, no claims of causality or guaranteed outcomes. '+json.dumps({'community':profile['name'],'comparison':r},ensure_ascii=False),tokens=500)
                r['recommendation']=text(raw.get('recommendation'),400,'local creative recommendation')
            finally:self.m.ai_lock.release()
        else:r['recommendation']='Keep the same audience, CTA and measurement period; test one original creative element at a time. Collect evidence for every variant.'
        return r
    def report(self,data,day=None,refresh=True):
        brand=data.get('brand');_,_,_,rows,_=self.ctx(data);r=growth_report(rows,brand,data.get('period'),day)
        with self.m.lock:
            old=next((v for v in self.state['reports'] if (v['brand'],v['period'],v['end'])==(brand,r['period'],r['end'])),None)
            if old and not refresh:return copy.deepcopy(old)
            r.update(id=old['id'] if old else uid(),created=time.time());self.state['reports']=[r,*[v for v in self.state['reports'] if v is not old]][:240];self.m.save();return copy.deepcopy(r)
    def report_settings(self,data):
        self.ctx(data);enabled=data.get('enabled');period=data.get('period')
        if type(enabled)!=bool or period not in ('weekly','monthly','both') or enabled and data.get('confirm') is not True:raise ValueError('Approve local automatic reporting and choose a period.')
        with self.m.lock:
            row={'enabled':enabled,'period':period};self.state['report_settings'][data['brand']]=row;self.m.save();return row
    def tick(self,day=None):
        with self.m.lock:settings=copy.deepcopy(self.state['report_settings']);brands=set(self.m.brands)
        for brand,s in settings.items():
            if brand not in brands or not s.get('enabled'):continue
            for period in ('weekly','monthly') if s['period']=='both' else (s['period'],):
                with self.m.lock:
                    if not self.state['report_settings'].get(brand,{}).get('enabled'):break
                try:self.report({'brand':brand,'period':period},day,False)
                except ValueError:pass
    def loop(self):
        while not self.stop.is_set():
            try:self.tick()
            except Exception:pass
            self.stop.wait(120)
    def motion(self,data):
        if data.get('confirm') is not True:raise ValueError('Confirm local motion graphics rendering.')
        _,kit,_,_,_=self.ctx(data);asset=data.get('asset')
        with self.m.lock:
            src=self.m.asset_path(asset);synthetic=bool(src and (asset.startswith('g:') or any(a.get('synthetic') for a in self.m.assets if 'u:'+a['id']==asset)))
        if not src or src.stat().st_size>MAX_VIDEO:raise ValueError('Choose an available MP4 under 100 MiB.')
        if not self.m.montage_lock.acquire(blocking=False):raise ValueError('Another media edit is running.')
        nid=uid();dest=self.m.uploads/(nid+'.mp4')
        try:
            with tempfile.TemporaryDirectory(dir=self.m.uploads) as tmp:
                out=Path(tmp)/'motion.mp4';duration,audio=motion_render(src,out,tmp,data,kit)
                if not 0<out.stat().st_size<=MAX_VIDEO:raise ValueError('Motion result exceeds size limit.')
                out.replace(dest)
            name=text(data.get('headline'),80,'title');row={'brand':data['brand'],'asset':'u:'+nid,'source':asset,'title':name,'style':data['style'],'url':'/social-media/'+nid+'.mp4','duration':duration,'audio':audio,'created':time.time()}
            entry={'id':nid,'name':name+' motion graphics','type':'Motion graphics MP4','size':dest.stat().st_size,'created':time.time(),'synthetic':synthetic}
            with self.m.lock:
                self.m.assets.append(entry);old=self.state['motion'];self.state['motion']=[row,*old][:60]
                try:self.m.save()
                except Exception:self.m.assets.remove(entry);self.state['motion']=old;raise
            return row
        except Exception:dest.unlink(missing_ok=True);raise
        finally:self.m.montage_lock.release()
    def diagnostics(self,data):
        _,_,_,_,posts=self.ctx(data);missing=[];pending=[]
        for p in posts:
            if p.get('asset') and not self.m.asset_path(p['asset']):missing.append({'id':p['id'],'title':p['title'],'action':'Reattach a saved original to a draft; do not retry an uncertain upload.'})
            for t in p['targets']:
                if t['status'] in ('needs_review','sending','failed','waiting_media'):pending.append({'id':p['id'],'title':p['title'],'platform':t['platform'],'status':t['status'],'action':'Check destination before retrying; inspect Planner.'})
        with self.m.lock:
            queues=[{'id':j['id'],'status':j['status']} for j in self.m.production['production_queue'] if j.get('request',{}).get('brand')==data['brand'] and j['status'] in ('failed','interrupted')]
        return {'missing_media':missing[:100],'publish_review':pending[:100],'production_review':queues[:100],'health':self.strategy.health(),'note':'Read-only diagnostics. No repairs, retries or deletes. Close application before backing up; use Verify UGN Backup.cmd to check archive integrity before restoring into a fresh extraction.'}
