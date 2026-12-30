"""Preview 21: strategy and measured analytics, reviewed draft pipelines, local health."""
from __future__ import annotations
import copy,csv,datetime as dt,hashlib,hmac,io,json,math,shutil,threading,time,uuid
from automation19 import totals,window,fingerprint
from command18 import observation,assistant_plan,integer,local_model
from control20 import optimization,whole
from production import text
from social import PLATFORMS

REQUIRED=('platform','reference','campaign','published','zone','impressions','clicks')
OPTIONAL=('engagements','conversions')
LIMITS={'x':280,'bluesky':300,'threads':500,'mastodon':500,'telegram':1024}
def uid():return uuid.uuid4().hex
def expanded_totals(rows):
    result=totals(rows)
    for k in OPTIONAL:
        present=[r[k] for r in rows if r.get(k) is not None];result[k]={'recorded_sum':sum(present) if present else None,'coverage':len(present),'complete':bool(rows) and len(present)==len(rows)}
    return result
def score_content(profile,kit,post,dupes=0,cta=''):
    caption=post['caption'];fold=caption.casefold();checks=[]
    def add(label,weight,passed,detail):
        checks.append({'check':label,'weight':weight,'passed':bool(passed),'detail':detail})
    expected=cta or kit.get('cta') or ''
    brand=profile['name'];links=[profile[k] for k in ('site','community') if profile.get(k)]
    add('Clear title',10,8<=len(post['title'].strip())<=100,'Use a descriptive title.')
    add('Brand identity',15,brand.casefold() in fold or brand.casefold() in post['title'].casefold(),'Include the saved community name.')
    add('Call to action',15,expected and expected.casefold() in fold,'Include the stated CTA.' if expected else 'Configure a CTA to pass this check.')
    add('Useful description',15,40<=len(caption.strip())<=1800,'Provide a meaningful caption of at least 40 characters.')
    add('Saved link',10,not links or any(l in caption for l in links),'Include a saved website or community link if configured.')
    add('Destination length',15,all(len(caption)<=LIMITS.get(t['platform'],1800) for t in post['targets']),'Check shorter destination-specific limits; do not rely on truncation.')
    add('Media readiness',10,not any(t['platform'] in ('instagram','youtube','tiktok') for t in post['targets']) or bool(post.get('asset') or post.get('render')),'Attach planned or finished video for video destinations.')
    add('Distinct wording',10,dupes==0,'Review identical captions before reusing them.')
    return {'id':post['id'],'title':post['title'],'score':sum(c['weight'] for c in checks if c['passed']),'checks':checks,'note':'Editorial checklist, not an AI prediction of engagement or content quality. Review facts and actual media.'}
def import_rows(raw,format_,brand,brands):
    if not isinstance(raw,str) or len(raw.encode())>2_000_000:raise ValueError('Choose an import below 2 MB.')
    if format_=='csv':
        reader=csv.DictReader(io.StringIO(raw.lstrip('\ufeff')))
        cols=reader.fieldnames or []
        if not set(REQUIRED)<=set(cols) or set(cols)-set(REQUIRED+OPTIONAL) or len(cols)!=len(set(cols)):raise ValueError('Required CSV columns: '+','.join(REQUIRED)+'; optional: '+','.join(OPTIONAL))
        source=list(reader)
    elif format_=='json':
        try:source=json.loads(raw)
        except ValueError:raise ValueError('Invalid JSON array.') from None
    else:raise ValueError('Choose CSV or JSON.')
    if not isinstance(source,list) or not 1<=len(source)<=5000:raise ValueError('Import 1–5,000 post rows.')
    result=[];seen=set()
    for d in source:
        if not isinstance(d,dict) or None in d or set(d)-set(REQUIRED+OPTIONAL):raise ValueError('Invalid analytics row fields.')
        row=dict(d,brand=brand)
        for k in ('impressions','clicks',*OPTIONAL):
            val=row.get(k)
            if k in OPTIONAL and val in ('',None):row[k]=None;continue
            if isinstance(val,str) and val.strip().isdigit():val=int(val.strip())
            row[k]=integer(val,k)
        v=observation(row,brands,PLATFORMS)
        for k in OPTIONAL:v[k]=row[k]
        key=(v['platform'],v['reference'])
        if key in seen:raise ValueError('Duplicate platform/reference within import. Clean the source first.')
        seen.add(key);result.append(v)
    return result

class StrategyStudio:
    def __init__(self,manager,marketing,command,automation,controller):
        self.m=manager;self.marketing=marketing;self.command=command;self.automation=automation;self.controller=controller;self.lock=threading.Lock()
        with self.m.lock:
            self.state=self.m.production.setdefault('strategy21',{})
            self.state.setdefault('pipelines',[]);self.state.setdefault('runs',[])
            for r in self.state['runs']:
                if r['status']=='running':r.update(status='interrupted',detail='Interrupted. Review recorded steps and drafts before starting another run.')
            self.m.save()
    def snapshot(self):
        with self.m.lock:return copy.deepcopy(self.state)
    def analytics(self,data):
        brand=data.get('brand');_,_,_,rows,_=self.controller.ctx(brand);days=whole(data.get('days',30),7,365,'lookback')
        campaign=data.get('campaign','');platform=data.get('platform','')
        if not isinstance(campaign,str) or len(campaign)>100 or platform and platform not in PLATFORMS:raise ValueError('Choose a valid analytics filter.')
        end=dt.date.today();start=end-dt.timedelta(days=days-1);selected=window([r for r in rows if r['brand']==brand and (not campaign or r['campaign'].casefold()==campaign.casefold()) and (not platform or r['platform']==platform)],start,end)
        by_campaign=[dict(campaign=k,metrics=expanded_totals([r for r in selected if r['campaign']==k])) for k in sorted({r['campaign'] for r in selected})]
        by_platform=[dict(platform=k,metrics=expanded_totals([r for r in selected if r['platform']==k])) for k in sorted({r['platform'] for r in selected})]
        return {'start':start.isoformat(),'end':end.isoformat(),'total':expanded_totals(selected),'campaigns':by_campaign,'platforms':by_platform,'rows':selected[:5000],'note':'Cumulative post metrics grouped by actual publication dates. Unknown engagement/conversions are null, not zero; coverage may differ. Not attributed unique people.'}
    def import_preview(self,data):
        brand=data.get('brand')
        with self.m.lock:
            if brand not in self.m.brands:raise ValueError('Choose a community.')
            rows=import_rows(data.get('raw'),data.get('format'),brand,self.m.brands)
            current={(r['platform'],r['reference']):r for r in self.m.production['posting_observations'] if r['brand']==brand}
            existing=[current.get((r['platform'],r['reference'])) for r in rows]
            canonical=[{k:v for k,v in r.items() if k!='updated'} for r in rows]
            token=hmac.new(self.m.review_key,json.dumps([brand,canonical,existing],sort_keys=True,ensure_ascii=False).encode(),hashlib.sha256).hexdigest()
            return {'ticket':token,'count':len(rows),'updates':sum(r is not None for r in existing),'new':sum(r is None for r in existing),'sample':canonical[:10]}
    def import_apply(self,data):
        if data.get('confirm') is not True or not isinstance(data.get('ticket'),str):raise ValueError('Review and confirm import.')
        with self.m.lock:
            p=self.import_preview(data)
            if not hmac.compare_digest(p['ticket'],data['ticket']):raise ValueError('Import data or existing observations changed; preview again.')
            rows=import_rows(data['raw'],data['format'],data['brand'],self.m.brands)
            keys={(r['brand'],r['platform'],r['reference']) for r in rows}
            old=self.m.production['posting_observations'];remaining=[r for r in old if (r['brand'],r['platform'],r['reference']) not in keys]
            if len(remaining)+len(rows)>10000:raise ValueError('Observation limit reached.')
            self.m.production['posting_observations']=rows+remaining
            try:self.m.save()
            except Exception:self.m.production['posting_observations']=old;raise
            return {'count':len(rows),'updated':p['updates'],'new':p['new']}
    def score(self,data):
        brand=data.get('brand');profile,kit,voice,obs,posts=self.controller.ctx(brand);ids=data.get('ids');cta=data.get('cta','')
        if not isinstance(cta,str) or len(cta)>100:raise ValueError('CTA too long.')
        if ids is not None and (not isinstance(ids,list) or len(ids)>90 or any(not isinstance(i,str) for i in ids)):raise ValueError('Choose up to 90 posts.')
        selected=[p for p in posts if p['id'] in ids] if ids is not None else [p for p in posts if all(t['status']=='draft' for t in p['targets'])][:90]
        if ids is not None and len(selected)!=len(set(ids)):raise ValueError('Post not found in community.')
        counts={}
        for p in posts:
            key=' '.join(p['caption'].casefold().split());counts[key]=counts.get(key,0)+1
        scores=[]
        for p in selected:
            r=score_content(profile,kit,p,counts[' '.join(p['caption'].casefold().split())]-1,cta)
            if p.get('asset') and not self.m.asset_path(p['asset']):
                c=next(c for c in r['checks'] if c['check']=='Media readiness')
                if c['passed']:r['score']-=c['weight']
                c.update(passed=False,detail='Selected media file is missing.')
            r['observed']=expanded_totals([o for o in obs if o['brand']==brand and o['reference']==p['id']])
            scores.append(r)
        return {'scores':scores,'average':round(sum(r['score'] for r in scores)/len(scores),1) if scores else None,'note':'Score is an explainable editorial checklist, not predicted reach. Recorded performance is displayed separately.'}
    def recommend(self,data):
        brand=data.get('brand');profile,kit,voice,rows,posts=self.controller.ctx(brand);days=whole(data.get('days',30),7,90,'lookback')
        measured=optimization(rows,brand,days,data.get('campaign',''))
        result={'optimization':measured,'suggestions':[]}
        if any(p['qualified'] for p in measured['platforms']):
            for a in measured['actions'][:3]:result['suggestions'].append({'title':a['action'],'detail':a['detail']})
        else:result['suggestions'].append({'title':'Measurement first','detail':'Collect actual impressions and clicks before evaluating creative. Use a consistent campaign name.'})
        scores=self.score({'brand':brand,'cta':data.get('cta','')})
        if scores['scores']:
            low=min(scores['scores'],key=lambda r:r['score']);failed=[c['check'] for c in low['checks'] if not c['passed']]
            if failed:result['suggestions'].append({'title':'Review '+low['title'],'detail':'Improve '+', '.join(failed)+' before scheduling.'})
        result['suggestions'].append({'title':'Controlled experiment','detail':'Test one original opening hook or CTA against a comparable alternative and record measured results.'})
        return result
    def strategy(self,data):
        plan=self.command.plan(data)
        return {'plan':plan,'recommendations':self.recommend({'brand':plan['brand'],'campaign':plan['topic'],'days':30,'cta':plan['cta']})}
    def save_pipeline(self,data):
        brand=data.get('brand');profile,_,_,rows,_=self.controller.ctx(brand);name=text(data.get('name'),80,'pipeline name')
        model=local_model(data)
        spec={k:data.get(k) for k in ('brand','topic','goal','facts','cta','days','platforms','zone')}
        assistant_plan(profile,brand,dict(spec,model=''),rows,PLATFORMS)
        spec.update(model=model,local_only_confirm=data.get('local_only_confirm') is True)
        steps=data.get('steps')
        if not isinstance(steps,list) or not steps or any(s not in ('score','review','report') for s in steps) or len(set(steps))!=len(steps):raise ValueError('Choose pipeline follow-up steps.')
        with self.m.lock:
            old=next((p for p in self.state['pipelines'] if p['brand']==brand and p['name'].casefold()==name.casefold()),None)
            if not old and len(self.state['pipelines'])>=60:raise ValueError('Pipeline limit reached.')
            p={'id':old['id'] if old else uid(),'brand':brand,'name':name,'spec':spec,'steps':steps,'updated':time.time()}
            self.state['pipelines']=[p,*[v for v in self.state['pipelines'] if v is not old]];self.m.save();return copy.deepcopy(p)
    def run_pipeline(self,data):
        if data.get('confirm') is not True:raise ValueError('Approve draft creation and the saved pipeline.')
        if not self.lock.acquire(blocking=False):raise ValueError('Another pipeline is running.')
        try:
            with self.m.lock:
                p=next((p for p in self.state['pipelines'] if p['id']==data.get('id')),None)
                if not p:raise ValueError('Choose a saved pipeline.')
                spec=copy.deepcopy(p)
                if len(self.m.posts)+spec['spec']['days']>5000:raise ValueError('Draft limit reached.')
                if 'review' in spec['steps'] and len(self.controller.state['reviews'])+spec['spec']['days']>1000:raise ValueError('Review queue limit reached.')
                run={'id':uid(),'pipeline':p['id'],'brand':p['brand'],'name':p['name'],'status':'running','created':time.time(),'steps':[],'detail':'Preparing strategy'}
                self.state['runs'].insert(0,run);self.state['runs']=self.state['runs'][:60];self.m.save()
            def record(step,result):
                with self.m.lock:run['steps'].append({'step':step,'result':result});self.m.save()
            try:
                plan=self.command.plan(spec['spec']);record('strategy',{'id':plan['id'],'days':plan['days'],'advice':plan['advice']})
                drafts=self.m.strategy_create({'id':plan['id'],'confirm':True});ids=[p['id'] for p in drafts];record('drafts',{'count':len(ids),'ids':ids})
                for step in spec['steps']:
                    if step=='score':result=self.score({'brand':spec['brand'],'ids':ids,'cta':plan['cta']})
                    elif step=='review':
                        reviews=[self.controller.request_review({'id':i,'confirm':True}) for i in ids]
                        result={'count':len(reviews),'ids':[r['id'] for r in reviews]}
                    else:result=self.automation.report({'brand':spec['brand'],'period':'weekly'})
                    record(step,result)
                update={'status':'complete','detail':'Draft-only pipeline complete. Review before scheduling.'}
            except Exception as e:update={'status':'failed','detail':str(e)[:240]+'; completed steps remain saved.'}
            with self.m.lock:run.update(update);self.m.save();return copy.deepcopy(run)
        finally:self.lock.release()
    def remove(self,data):
        with self.m.lock:
            p=next((p for p in self.state['pipelines'] if p['id']==data.get('id')),None)
            if not p:raise ValueError('Pipeline not found.')
            self.state['pipelines'].remove(p);self.m.save();return {'ok':True}
    def health(self):
        from dependencies import status as deps
        from model_setup import status as models
        s=self.m.studio;free=shutil.disk_usage(s.root).free
        with self.m.lock:
            missing=[]
            for p in self.m.posts:
                if p.get('asset') and not self.m.asset_path(p['asset']):missing.append(p['id'])
            statuses={}
            for p in self.m.posts:
                for t in p['targets']:statuses[t['status']]=statuses.get(t['status'],0)+1
            queue={}
            for j in self.m.production.get('production_queue',[]):queue[j['status']]=queue.get(j['status'],0)+1
            pipeline={}
            for r in self.state['runs']:pipeline[r['status']]=pipeline.get(r['status'],0)+1
        with s.lock:
            renders={}
            for j in s.jobs:renders[j['status']]=renders.get(j['status'],0)+1
        d=deps();m=models(s.root)
        checks=[{'name':'Disk free','status':'ok' if free>=2*1024**3 else 'review','detail':str(round(free/1024**3,2))+' GiB free'},
                {'name':'FFmpeg','status':'ok' if d['available'] else 'optional','detail':'Available' if d['available'] else 'Install media tools for video functions'},
                {'name':'Local rendering worker','status':'ok' if s.worker.is_alive() else 'review','detail':'Worker thread alive' if s.worker.is_alive() else 'Restart application'},
                {'name':'Social queue worker','status':'ok' if self.m.worker and self.m.worker.is_alive() else 'optional','detail':'Worker alive' if self.m.worker and self.m.worker.is_alive() else 'Worker not started'},
                {'name':'Draft media references','status':'review' if missing else 'ok','detail':str(len(missing))+' posts reference missing media'},
                {'name':'GPU mode','status':'optional','detail':'Engine mode enabled' if s.enabled else 'UI-only; GPU engine not started'},
                {'name':'Whisper','status':'ok' if m['whisper_ready'] else 'optional','detail':'Installed' if m['whisper_ready'] else 'Optional CPU speech model not installed'}]
        return {'checks':checks,'publishing':statuses,'production_queue':queue,'renders':renders,'pipelines':pipeline,'missing_media_posts':missing[:100],'checked':time.time(),'note':'Local diagnostic snapshot only; no network service or live social permission test.'}
