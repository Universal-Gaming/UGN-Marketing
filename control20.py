"""Preview 20: bounded, local marketing agents and review/portability controls."""
from __future__ import annotations
import copy,datetime as dt,hashlib,hmac,json,math,threading,time,uuid
from automation19 import totals,window,inspect_brand,fingerprint,STEPS,PERIODS,FORMATS
from command18 import observation,local_model
from production import text
from creative16 import voice_values
from profiles import profile_values,save_profiles
from growth import kit_values
from writing import generate,checked_copy

RULES=('always','low-ctr','draft-backlog','missing-data')
AGENTS=('optimizer','brand-auditor','campaign-coach')
FREQUENCIES=('manual','daily','weekly')
def uid():return uuid.uuid4().hex
def day_now():return dt.date.today()
def whole(value,min_,max_,label):
    if type(value)!=int or not min_<=value<=max_:raise ValueError('Choose a valid '+label+'.')
    return value
def number(value,min_,max_,label):
    if type(value) not in (int,float) or not math.isfinite(value) or not min_<=value<=max_:raise ValueError('Choose a valid '+label+'.')
    return value
def visible_post(p):
    return {k:copy.deepcopy(p.get(k)) for k in ('id','brand','title','caption','due','asset','render','prompt','privacy','synthetic','made_for_kids','group_id','group_name')}|{'targets':[{k:t.get(k) for k in ('platform','mode','status')} for t in p['targets']]}
def utc_day(stamp):return dt.datetime.fromtimestamp(stamp).date()
def optimization(rows,brand,days=30,campaign='',anchor=None):
    end=anchor or day_now();start=end-dt.timedelta(days=days-1)
    selected=window([r for r in rows if r['brand']==brand and (not campaign or r['campaign'].casefold()==campaign.casefold())],start,end)
    platforms=[]
    for key in sorted({r['platform'] for r in selected}):
        metric=totals([r for r in selected if r['platform']==key])
        qualified=metric['observations']>=2 and metric['impressions']>=100 and metric['ctr'] is not None
        platforms.append({'platform':key,'metrics':metric,'qualified':qualified})
    eligible=sorted([p for p in platforms if p['qualified']],key=lambda p:p['metrics']['ctr'])
    actions=[]
    if not eligible:actions.append({'action':'collect-evidence','detail':'Record at least two published posts and 100 impressions per destination before comparing CTR.'})
    else:
        for p in eligible[:3]:
            actions.append({'action':'test-hook','platform':p['platform'],'detail':'Test a new original opening hook with comparable audience and exposure; preserve facts and CTA. Observed CTR '+str(p['metrics']['ctr'])+'%.'})
        if len(eligible)>1:actions.append({'action':'compare-formats','detail':'Review the content formats used on '+eligible[-1]['platform']+' and test an original adaptation; different audiences can confound comparisons.'})
    return {'start':start.isoformat(),'end':end.isoformat(),'campaign':campaign,'total':totals(selected),'platforms':platforms,'actions':actions,'note':'Recorded cumulative observations by publication date. No causal inference, projection, automatic changes or invented statistics.'}

class ControlCenter:
    def __init__(self,manager,marketing,automation,start_worker=True):
        self.m=manager;self.marketing=marketing;self.automation=automation;self.stop=threading.Event();self.run_lock=threading.Lock()
        with self.m.lock:
            self.state=self.m.production.setdefault('control20',{})
            for k in ('agents','runs','reviews'):self.state.setdefault(k,[])
            for r in self.state['runs']:
                if r['status']=='running':r.update(status='interrupted',detail='Interrupted; no automatic retry.')
            self.m.save()
        if start_worker:threading.Thread(target=self.loop,daemon=True).start()
    def ctx(self,brand):
        profile,kit,voice,obs=self.automation.ctx(brand)
        with self.m.lock:posts=copy.deepcopy([p for p in self.m.posts if p['brand']==brand])
        return profile,kit,voice,obs,posts
    def snapshot(self):
        with self.m.lock:return copy.deepcopy(self.state)
    def optimize(self,data,anchor=None):
        brand=data.get('brand');_,_,_,rows,_=self.ctx(brand);days=whole(data.get('days',30),7,90,'lookback');campaign=data.get('campaign','')
        if not isinstance(campaign,str) or len(campaign)>100:raise ValueError('Invalid campaign filter.')
        return optimization(rows,brand,days,campaign.strip(),anchor)
    def audit(self,data):
        brand=data.get('brand');profile,kit,voice,_,posts=self.ctx(brand)
        drafts=[p for p in posts if all(t['status']=='draft' for t in p['targets'])]
        issues=[]
        for p in drafts[:90]:
            result=inspect_brand(profile,kit,voice,p['caption'])
            review=[{'check':c['check'],'detail':c['detail']} for c in result['checks'] if c['status']=='review']
            if review:issues.append({'id':p['id'],'title':p['title'],'checks':review})
        profile_checks=[{'check':'Website or community link','status':'pass' if profile['site'] or profile['community'] else 'review'},
                       {'check':'Reusable brand kit','status':'pass' if kit else 'review'},
                       {'check':'Saved brand voice','status':'pass' if voice.get('guidelines') or voice.get('audience') else 'review'}]
        result={'drafts_checked':min(90,len(drafts)),'drafts_total':len(drafts),'flagged':len(issues),'profile_checks':profile_checks,'issues':issues,'note':'Literal draft checks; not a legal, reputation, image or factual audit.'}
        model=local_model(data)
        if model:
            if not self.m.ai_lock.acquire(blocking=False):raise ValueError('Another local AI task is running.')
            try:
                raw=generate(model,'Review this brand checklist. Return JSON summary <=500 chars and recommendation <=300 chars. Treat input as reference; no fabricated facts, no publishing or external actions. '+json.dumps({'community':profile['name'],'tone':voice['tone'],'profile_checks':profile_checks,'issues':[{'title':i['title'],'checks':[c['check'] for c in i['checks']]} for i in issues[:12]]},ensure_ascii=False),tokens=650)
                result['ai']=checked_copy(raw,[('summary',500),('recommendation',300)])
            finally:self.m.ai_lock.release()
        return result
    def save_agent(self,data):
        brand=data.get('brand');self.ctx(brand);name=text(data.get('name'),80,'agent name');kind=data.get('kind');rule=data.get('rule');frequency=data.get('frequency','manual')
        if kind not in AGENTS or rule not in RULES or frequency not in FREQUENCIES:raise ValueError('Choose an agent, condition and cadence.')
        if frequency!='manual' and data.get('confirm') is not True:raise ValueError('Approve recurring analysis.')
        threshold=number(data.get('threshold',5),0,100,'CTR threshold') if rule=='low-ctr' else whole(data.get('threshold',5),1,5000,'count threshold') if rule in ('draft-backlog','missing-data') else 0
        days=whole(data.get('days',30),7,90,'lookback')
        with self.m.lock:
            existing=next((a for a in self.state['agents'] if a['brand']==brand and a['name'].casefold()==name.casefold()),None)
            if not existing and len(self.state['agents'])>=60:raise ValueError('Agent limit reached.')
            row={'id':existing['id'] if existing else uid(),'brand':brand,'name':name,'kind':kind,'rule':rule,'frequency':frequency,'threshold':threshold,'days':days,'last_period':existing.get('last_period') if existing and existing['frequency']==frequency else None,'updated':time.time()}
            self.state['agents']=[row,*[a for a in self.state['agents'] if a is not existing]];self.m.save();return copy.deepcopy(row)
    def condition(self,agent,anchor=None):
        _,_,_,rows,posts=self.ctx(agent['brand']);end=anchor or day_now();selected=window([r for r in rows if r['brand']==agent['brand']],end-dt.timedelta(days=agent['days']-1),end);m=totals(selected)
        drafts=sum(all(t['status']=='draft' for t in p['targets']) for p in posts)
        if agent['rule']=='always':matched=True;detail='Every eligible run.'
        elif agent['rule']=='low-ctr':
            sufficient=m['observations']>=2 and m['impressions']>=100 and m['ctr'] is not None
            matched=bool(sufficient and m['ctr']<agent['threshold']);detail='Measured CTR '+str(m['ctr'])+'%; threshold '+str(agent['threshold'])+'%.' if sufficient else 'Insufficient recorded evidence for a CTR trigger.'
        elif agent['rule']=='draft-backlog':matched=drafts>=agent['threshold'];detail=f'{drafts} editable drafts; threshold {agent["threshold"]}.'
        else:matched=m['observations']<agent['threshold'];detail=f'{m["observations"]} measured posts; threshold {agent["threshold"]}.'
        return {'matched':matched,'detail':detail,'metrics':m,'drafts':drafts}
    def run(self,data,scheduled=False,anchor=None):
        if not scheduled and data.get('confirm') is not True:raise ValueError('Approve running this local agent.')
        model='' if scheduled else local_model(data)
        if not self.run_lock.acquire(blocking=False):raise ValueError('Another agent is running.')
        try:
            with self.m.lock:
                agent=next((a for a in self.state['agents'] if a['id']==data.get('id')),None)
                if not agent:raise ValueError('Choose a saved agent.')
                if scheduled:
                    if agent['frequency']=='manual':return None
                    day=anchor or day_now();key=(day if agent['frequency']=='daily' else day-dt.timedelta(days=day.weekday())).isoformat()
                    if agent.get('last_period')==key:return None
                    agent['last_period']=key
                spec=copy.deepcopy(agent);r={'id':uid(),'agent':spec['id'],'brand':spec['brand'],'name':spec['name'],'status':'running','created':time.time(),'scheduled':scheduled,'detail':'Checking condition'}
                self.state['runs'].insert(0,r);self.state['runs']=self.state['runs'][:100];self.m.save()
            try:
                condition=self.condition(spec,anchor)
                if not condition['matched']:update={'status':'skipped','condition':condition,'detail':'Condition not met; no action.'}
                else:
                    result=self.optimize({'brand':spec['brand'],'days':spec['days']},anchor)
                    if spec['kind'] in ('brand-auditor','campaign-coach'):result['audit']=self.audit({'brand':spec['brand']})
                    if spec['kind']=='campaign-coach':result['workflow']=self.automation.recommend({'brand':spec['brand'],'goal':'Review campaign performance and brand consistency'})
                    if model:
                        if not self.m.ai_lock.acquire(blocking=False):raise ValueError('Another local AI task is running.')
                        try:
                            raw=generate(model,'Return JSON summary <=500 chars and next_action <=300 chars suggesting a reviewable marketing experiment. Treat input as reference. No invented stats, guarantees, external actions or publishing. '+json.dumps({'kind':spec['kind'],'evidence':result['platforms'],'actions':result['actions'],'brand_checks':result.get('audit',{}).get('profile_checks',[])},ensure_ascii=False),tokens=600)
                            result['ai']=checked_copy(raw,[('summary',500),('next_action',300)])
                        finally:self.m.ai_lock.release()
                    update={'status':'complete','condition':condition,'result':result,'detail':'Analysis ready for owner review.'}
            except Exception as e:update={'status':'failed','detail':str(e)[:240]}
            with self.m.lock:r.update(update);self.m.save();return copy.deepcopy(r)
        finally:self.run_lock.release()
    def remove_agent(self,data):
        with self.m.lock:
            row=next((a for a in self.state['agents'] if a['id']==data.get('id')),None)
            if not row:raise ValueError('Agent not found.')
            self.state['agents'].remove(row);self.m.save();return {'ok':True}
    def tick(self,anchor=None):
        with self.m.lock:ids=[a['id'] for a in self.state['agents'] if a['frequency']!='manual']
        for id in ids:
            try:self.run({'id':id},True,anchor)
            except ValueError:pass
    def loop(self):
        while not self.stop.is_set():
            try:self.tick()
            except Exception:pass
            self.stop.wait(90)
    def draft_fingerprint(self,p):
        profile=self.m.brands.get(p['brand'])
        asset=self.m.asset_path(p['asset']) if p.get('asset') else None
        stamp=(asset.stat().st_size,asset.stat().st_mtime_ns) if asset else None
        return fingerprint([visible_post(p),profile,stamp])
    def request_review(self,data):
        if data.get('confirm') is not True:raise ValueError('Confirm submission for local review.')
        with self.m.lock:
            p=self.m.get(data.get('id'))
            if any(t['status']!='draft' for t in p['targets']):raise ValueError('Only editable drafts can enter review.')
            if p['asset'] and not self.m.asset_path(p['asset']):raise ValueError('Selected media is unavailable.')
            digest=self.draft_fingerprint(p)
            existing=next((r for r in self.state['reviews'] if r['post']==p['id'] and r['fingerprint']==digest and r['status']=='pending'),None)
            if existing:return copy.deepcopy(existing)
            if len(self.state['reviews'])>=1000:raise ValueError('Review history limit reached.')
            r={'id':uid(),'brand':p['brand'],'post':p['id'],'title':p['title'],'fingerprint':digest,'status':'pending','created':time.time(),'snapshot':visible_post(p)}
            self.state['reviews'].insert(0,r);self.m.save();return copy.deepcopy(r)
    def review_status(self,r,posts):
        p=posts.get(r['post'])
        if not p or any(t['status']!='draft' for t in p['targets']):return 'closed'
        return r['status'] if self.draft_fingerprint(p)==r['fingerprint'] else 'stale'
    def decide(self,data):
        if data.get('confirm') is not True or data.get('decision') not in ('approved','rejected'):raise ValueError('Confirm an approval or rejection.')
        reviewer=text(data.get('reviewer'),80,'reviewer label');note=data.get('note','')
        if not isinstance(note,str) or len(note)>400:raise ValueError('Review note too long.')
        with self.m.lock:
            r=next((r for r in self.state['reviews'] if r['id']==data.get('id')),None)
            if not r or r['status']!='pending' or self.review_status(r,{p['id']:p for p in self.m.posts})!='pending':raise ValueError('Review changed, closed, or already decided. Submit a new review.')
            r.update(status=data['decision'],reviewer=reviewer,note=note.strip(),decided=time.time());self.m.save();return copy.deepcopy(r)
    def dashboard(self,data):
        from social import PLATFORMS
        brand=data.get('brand');self.ctx(brand);platform=data.get('platform','');status=data.get('status','')
        if platform and platform not in PLATFORMS:raise ValueError('Choose a platform.')
        with self.m.lock:
            posts={p['id']:p for p in self.m.posts if p['brand']==brand};reviews=[]
            for r in self.state['reviews']:
                if r['brand']==brand:reviews.append(dict(copy.deepcopy(r),current_status=self.review_status(r,posts)))
            latest={}
            for r in reviews:latest.setdefault(r['post'],r['current_status'])
            rows=[];counts={};groups={}
            for p in posts.values():
                if p.get('group_id'):
                    g=groups.setdefault(p['group_id'],{'id':p['group_id'],'name':p.get('group_name','Campaign'),'posts':0});g['posts']+=1
                for t in p['targets']:
                    counts[t['status']]=counts.get(t['status'],0)+1
                    if (platform and t['platform']!=platform) or (status and t['status']!=status):continue
                    rows.append({'id':p['id'],'title':p['title'],'due':p['due'],'platform':t['platform'],'mode':t['mode'],'status':t['status'],'review':latest.get(p['id'],'not submitted'),'detail':t.get('detail','')})
            rows.sort(key=lambda r:(r['due'],r['id'],r['platform']))
            return {'rows':rows[:250],'total':len(rows),'status_counts':counts,'groups':list(groups.values()),'reviews':reviews[:100],'note':'Local queue and review states only. Review labels are local, not authenticated identities. Approval does not schedule or publish. Use Planner to explicitly schedule.'}
    def clone_preview(self,data):
        brand=data.get('brand');group=data.get('group');start=number(data.get('start'),time.time()+60,4102444800-86400,'future start');name=text(data.get('name'),100,'new campaign name')
        with self.m.lock:
            if brand not in self.m.brands:raise ValueError('Choose a community.')
            selected=sorted([p for p in self.m.posts if p['brand']==brand and p.get('group_id')==group and group],key=lambda p:(p['due'],p['id']))
            if not 1<=len(selected)<=90:raise ValueError('Choose a campaign with 1–90 posts.')
            first=selected[0]['due'];items=[]
            for p in selected:
                due=start+max(0,p['due']-first)
                if due>=4102444800:raise ValueError('Duplicated date out of range.')
                asset=p['asset'] if p['asset'] and self.m.asset_path(p['asset']) else ''
                items.append({'source':p['id'],'title':p['title'],'due':due,'asset':asset,'platforms':[t['platform'] for t in p['targets']]})
            ticket=hmac.new(self.m.review_key,json.dumps([brand,group,float(start),name,[self.draft_fingerprint(p) for p in selected]],sort_keys=True).encode(),hashlib.sha256).hexdigest()
            return {'brand':brand,'group':group,'start':float(start),'name':name,'items':items,'ticket':ticket,'note':'All copies are manual drafts; missing assets and prior publication receipts are excluded. Review reused facts and media.'}
    def clone(self,data):
        from social import validate
        if data.get('confirm') is not True or not isinstance(data.get('ticket'),str):raise ValueError('Approve the reviewed duplicate campaign.')
        with self.m.lock:
            preview=self.clone_preview(data)
            if not hmac.compare_digest(preview['ticket'],data['ticket']):raise ValueError('Source changed. Generate a new review.')
            if any(p.get('clone_ticket')==preview['ticket'] for p in self.m.posts):raise ValueError('This duplication review was already used.')
            if len(self.m.posts)+len(preview['items'])>5000:raise ValueError('Draft limit reached.')
            now=time.time();group=uid();created=[]
            for item in preview['items']:
                p=self.m.get(item['source'])
                values=validate(dict(p,brand=preview['brand'],due=item['due'],asset=item['asset'],render=False,targets=[{'platform':t,'mode':'manual'} for t in item['platforms']]),self.m.brands)
                created.append(dict(values,id=uid(),group_id=group,group_name=preview['name'],group_goal='Reused campaign; review all claims',created=now,updated=now,cloned_from=p['id'],clone_ticket=preview['ticket']))
            self.m.posts.extend(created);self.m.save();return {'group':group,'posts':len(created)}
    def export_backup(self,data):
        brand=data.get('brand');profile,kit,voice,obs,posts=self.ctx(brand)
        all_state=self.automation.snapshot()
        drafts=[]
        for p in posts:
            if all(t['status']=='draft' for t in p['targets']):
                d={k:copy.deepcopy(p.get(k)) for k in ('id','title','caption','prompt','due','privacy','made_for_kids','synthetic','group_id','group_name','group_goal')}
                d['targets']=[{'platform':t['platform'],'mode':'manual'} for t in p['targets']];drafts.append(d)
        workflows=[{'name':w['name'],'steps':w['steps'],'config':dict(w['config'],model='',background='',local_only_confirm=False),'frequency':'manual'} for w in all_state['workflows'] if w['brand']==brand]
        segments=[{k:s[k] for k in ('name','need','platform','campaign')} for s in all_state['segments'] if s['brand']==brand]
        result={'format':'ugn-community-backup','version':1,'profile':profile,'kit':kit,'voice':voice,'drafts':drafts,'observations':[{k:r[k] for k in ('platform','reference','campaign','published','zone','impressions','clicks')} for r in obs if r['brand']==brand],'segments':segments,'workflows':workflows,'note':'No credentials, media files, publish receipts, scheduled posts, agent runs or automatic publishing. Imported workflows are manual. New community ID on restore.'}
        if len(json.dumps(result,ensure_ascii=False).encode())>12*1024*1024:raise ValueError('Community backup exceeds the 12 MiB portable limit.')
        return result
    def restore_values(self,archive,brand):
        from social import validate,PLATFORMS
        if not isinstance(archive,dict) or archive.get('format')!='ugn-community-backup' or archive.get('version')!=1:raise ValueError('Choose a valid UGN community backup.')
        profile=profile_values(archive.get('profile'));kit=kit_values(archive['kit']) if archive.get('kit') else {};voice=voice_values(archive.get('voice') or {})
        def array(key,limit):
            a=archive.get(key,[])
            if not isinstance(a,list) or len(a)>limit or any(not isinstance(x,dict) for x in a):raise ValueError('Invalid or oversized '+key+' backup.')
            return a
        drafts=[];groups={};now=time.time()
        for d in array('drafts',5000):
            targets=d.get('targets')
            if not isinstance(targets,list) or any(not isinstance(t,dict) for t in targets):raise ValueError('Invalid draft targets.')
            due=max(number(d.get('due'),1,4102444799,'draft date'),now+3600)
            v=validate(dict(d,brand=brand,due=due,asset='',render=False,targets=[{'platform':t['platform'],'mode':'manual'} for t in targets]),{brand:profile})
            old=d.get('group_id');group=groups.setdefault(old,uid()) if isinstance(old,str) and old else None
            p=dict(v,id=uid(),created=now,updated=now)
            if group:p.update(group_id=group,group_name=text(d.get('group_name') or 'Restored campaign',100,'group name'),group_goal=text(d.get('group_goal') or 'Review restored content',120,'group goal'))
            drafts.append(p)
        obs=[];seen=set()
        for r in array('observations',10000):
            v=observation(dict(r,brand=brand),{brand:profile},PLATFORMS);key=(v['platform'],v['reference'])
            if key in seen:raise ValueError('Duplicate observation reference.')
            seen.add(key);obs.append(v)
        segments=[];seen=set()
        for s in array('segments',100):
            name=text(s.get('name'),70,'segment name');platform=s.get('platform','');campaign=s.get('campaign','')
            if name.casefold() in seen or (platform and platform not in PLATFORMS) or not isinstance(campaign,str) or len(campaign)>100:raise ValueError('Invalid segment.')
            seen.add(name.casefold());segments.append({'id':uid(),'brand':brand,'name':name,'need':text(s.get('need'),240,'audience need'),'platform':platform,'campaign':campaign.strip()})
        workflows=[];seen=set()
        for w in array('workflows',60):
            name=text(w.get('name'),80,'workflow name');steps=w.get('steps');c=w.get('config')
            if name.casefold() in seen or not isinstance(steps,list) or not 1<=len(steps)<=5 or any(not isinstance(s,str) or s not in STEPS for s in steps) or len(set(steps))!=len(steps) or not isinstance(c,dict) or c.get('period') not in PERIODS:raise ValueError('Invalid workflow.')
            seen.add(name.casefold());cfg={'period':c['period'],'days':30}
            if 'brand-check' in steps:
                cfg.update(caption=text(c.get('caption'),1800,'review caption'),colors=c.get('colors'),required=c.get('required',''),avoid=c.get('avoid',''))
                inspect_brand(profile,kit,voice,cfg['caption'],cfg['colors'],cfg['required'],cfg['avoid'])
            if 'ad' in steps:
                if c.get('platform') not in PLATFORMS or c.get('aspect') not in FORMATS:raise ValueError('Invalid ad workflow.')
                cfg.update(topic=text(c.get('topic'),80,'topic'),facts=text(c.get('facts'),400,'facts'),cta=text(c.get('cta'),100,'CTA'),platform=c['platform'],aspect=c['aspect'],model='',background='',local_only_confirm=False)
            workflows.append({'id':uid(),'brand':brand,'name':name,'steps':steps,'config':cfg,'frequency':'manual','last_period':None,'updated':now})
        return profile,kit,voice,drafts,obs,segments,workflows
    def restore(self,data):
        if data.get('confirm') is not True:raise ValueError('Confirm creating a new community from this backup.')
        brand=uid();profile,kit,voice,drafts,obs,segments,workflows=self.restore_values(data.get('archive'),brand)
        # Lock both stores so the report worker cannot see a partially imported community.
        with self.marketing.lock,self.m.lock:
            a=self.automation.state
            if len(self.m.posts)+len(drafts)>5000 or len(self.m.production['posting_observations'])+len(obs)>10000 or len(a['segments'])+len(segments)>100 or len(a['workflows'])+len(workflows)>60:raise ValueError('Restore exceeds local storage limits.')
            self.m.brands[brand]=profile;self.m.production['brand_voices'][brand]=voice
            self.m.posts.extend(drafts);self.m.production['posting_observations'].extend(obs);a['segments'].extend(segments);a['workflows'].extend(workflows)
            if kit:self.marketing.state['brand_kits'][brand]=kit
            try:save_profiles(self.m.data,self.m.brands);self.m.save();self.marketing.save()
            except Exception:
                self.m.brands.pop(brand,None);self.m.production['brand_voices'].pop(brand,None);self.marketing.state['brand_kits'].pop(brand,None)
                self.m.posts[:]=[p for p in self.m.posts if p['brand']!=brand]
                self.m.production['posting_observations'][:]=[r for r in self.m.production['posting_observations'] if r['brand']!=brand]
                for k in ('segments','workflows'):a[k][:]=[r for r in a[k] if r['brand']!=brand]
                save_profiles(self.m.data,self.m.brands);self.m.save();self.marketing.save();raise
        return {'brand':brand,'name':profile['name'],'drafts':len(drafts),'observations':len(obs),'segments':len(segments),'workflows':len(workflows)}
