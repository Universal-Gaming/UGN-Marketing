"""Local cross-platform repurposing and measured marketing experiments."""
import json,time,copy
from production import text
from creative16 import brand_copy
from writing import generate,checked_copy
from marketing import campaign_performance,recommendations

FORMATS={'discord':'wide','youtube':'wide','tiktok':'vertical','instagram':'vertical','facebook':'square','x':'square','reddit':'wide','telegram':'wide','mastodon':'square','threads':'square','linkedin':'wide','slack':'wide','pinterest':'vertical','bluesky':'square'}
HOOKS={'youtube':'Watch:', 'tiktok':'Discover:', 'instagram':'Take a look:', 'facebook':'Community update:', 'discord':'Community spotlight:', 'x':'Quick update:', 'reddit':'Community discussion:', 'telegram':'Update:', 'mastodon':'Community news:', 'threads':'Join the conversation:', 'linkedin':'Project update:', 'slack':'Community notice:', 'pinterest':'Explore:', 'bluesky':'Quick spotlight:'}

def values(data,create):
    topic=text(data.get('topic'),80,'a topic');facts=text(data.get('facts'),400,'verified details');cta=text(data.get('cta'),100,'a call to action')
    goal=text(data.get('goal') or 'Introduce the community',120,'a goal')
    platforms=data.get('platforms')
    if not isinstance(platforms,list) or not 1<=len(platforms)<=6 or any(not isinstance(p,str) or p not in FORMATS for p in platforms) or len(platforms)!=len(set(platforms)):raise ValueError('Choose 1–6 distinct destinations.')
    days=data.get('days',7)
    if type(days)!=int or days not in (3,7,14,30,90) or (create and days*len(platforms)>90):raise ValueError('Choose 3, 7, 14, 30 or 90 days; campaign production is limited to 90 destination-specific drafts in one batch.')
    mode=data.get('reframe','smart')
    if mode not in ('smart','fit'):raise ValueError('Choose a reframe mode.')
    length=data.get('length',15)
    if type(length)!=int or length not in (5,10,15,20,30):raise ValueError('Choose a clip length.')
    model=data.get('model','');vision=data.get('vision_model','')
    if not isinstance(model,str) or not isinstance(vision,str):raise ValueError('Invalid local model.')
    if (model or vision) and data.get('local_only_confirm') is not True:raise ValueError('Confirm Ollama cloud features are disabled.')
    return dict(topic=topic,facts=facts,cta=cta,goal=goal,platforms=platforms,days=days,reframe=mode,length=length,model=model,vision_model=vision)

def destination_copy(profile,kit,voice,brand,vals):
    from social import caption_for
    result={}
    for platform in vals['platforms']:
        d=brand_copy(profile,kit,voice,dict(vals,brand=brand,platform=platform,local_only_confirm=True))
        if not vals['model']:
            for v in d['variants']:
                v['caption']=caption_for(brand,HOOKS[platform]+' '+v['caption'],platform,{brand:profile})
        result[platform]={'format':FORMATS[platform],'variants':d['variants'],'mode':d['mode'],'note':'Review destination eligibility; publishing is not performed.'}
    return result

def make_drafts(vals,brand,profile,copies,variants,brands):
    from campaigns import brief_drafts,ANGLES
    from social import validate,PLATFORMS,caption_for
    start=time.time()+3600
    drafts=[];group=None
    for platform in vals['platforms']:
        rows=brief_drafts(dict(vals,brand=brand,platforms=[platform],start=start),brands,PLATFORMS,validate)
        if group is None:group=rows[0]['group_id']
        for i,p in enumerate(rows):
            copy_variant=copies[platform]['variants'][i%3]
            p['caption']=caption_for(brand,(ANGLES[i]+' · '+copy_variant['caption'])[:1800],platform,brands)
            p['asset']=variants[copies[platform]['format']];p['group_id']=group
            p['title']=(ANGLES[i]+' · '+vals['topic']+' · '+platform)[:100]
            p['render']=False
            drafts.append(p)
    return drafts

def optimize(rows,data):
    from social import PLATFORMS
    campaign=text(data.get('campaign'),100,'a measured campaign')
    goal=text(data.get('goal') or 'Improve campaign engagement',120,'a marketing goal')
    d=campaign_performance(rows,campaign,data.get('start'),data.get('end'))
    current=[r for r in rows if r['campaign']==campaign and d['start']<=r['date']<=d['end']]
    hints=recommendations(current,campaign)
    # Select only metrics that have sufficient recorded impressions and consistent counts.
    eligible=[p for p in d['platforms'] if p['current']['totals'] and p['current']['totals']['impressions']>=100 and p['current']['totals']['ctr'] is not None]
    experiments=[]
    for p in sorted(eligible,key=lambda v:v['current']['totals']['ctr'])[:3]:
        t=p['current']['totals'];prior=p['previous']['totals']
        evidence=f'{p["platform"]}: {t["ctr"]:.2f}% recorded CTR across {t["impressions"]} impressions and {p["current"]["days"]} measured days.'
        if prior and prior['ctr'] is not None:evidence+=f' Prior recorded CTR {prior["ctr"]:.2f}%; coverage may differ.'
        experiments.append({'platform':p['platform'],'experiment':'Test a different opening hook while keeping the offer, CTA and audience unchanged.','metric':'Click-through rate with recorded impressions','evidence':evidence})
    if not experiments:experiments=[{'platform':'all','experiment':'Record consistent impressions and clicks before comparing creative performance.','metric':'Coverage and click-through rate','evidence':'No qualifying measured platform in this window.'}]
    model=data.get('model','')
    if not isinstance(model,str):raise ValueError('Invalid local model.')
    if model and data.get('local_only_confirm') is not True:raise ValueError('Confirm Ollama cloud features are disabled.')
    mode='evidence-based rules'
    if model and eligible:
        evidence={'goal':goal,'campaign':campaign,'window':{k:d[k] for k in ('start','end','previous_start','previous_end','period_days')},'platforms':eligible,'guidance':hints['advice']}
        raw=generate(model,'Suggest 1–3 controlled marketing experiments based only on the measured evidence. No forecasts, invented data, guarantees, causal claims or recommendations to publish automatically. JSON experiments array of objects with platform (one eligible key), experiment <=300 chars and metric <=120 chars. '+json.dumps(evidence,ensure_ascii=False),tokens=1500)
        if not isinstance(raw.get('experiments'),list) or not 1<=len(raw['experiments'])<=3:raise ValueError('Local AI returned an invalid experiment plan.')
        choices={p['platform']:p for p in eligible};experiments=[]
        for item in raw['experiments']:
            v=checked_copy(item,[('platform',50),('experiment',300),('metric',120)])
            if v['platform'] not in choices:raise ValueError('AI suggested a platform without qualifying measurements.')
            t=choices[v['platform']]['current']['totals'];v['evidence']=f'{v["platform"]}: {t["ctr"]:.2f}% recorded CTR across {t["impressions"]} impressions.';experiments.append(v)
        mode='local AI with measured evidence'
    return {'mode':mode,'campaign':campaign,'goal':goal,'start':d['start'],'end':d['end'],'previous_start':d['previous_start'],'previous_end':d['previous_end'],'coverage_days':d['overall']['current']['days'],'period_days':d['period_days'],'overall':d['overall'],'experiments':experiments,'guidance':hints['advice'],'note':'Experiments are suggestions, not predictions. Compare equal periods and verify coverage. No campaign was changed.'}
