"""Local weekly report snapshots and grounded content ideas."""
import datetime as dt,json, re,base64,struct,zlib
from writing import generate,checked_copy
THEMES=('cosmic','emerald','ember','midnight')
def kit_values(data):
    out={}
    for key,limit in [('name',60),('tagline',180),('cta',45)]:
        v=data.get(key,'')
        if not isinstance(v,str) or len(v)>limit:raise ValueError('Invalid kit text.')
        out[key]=v.strip()
    if not out['name']:raise ValueError('Enter a brand name.')
    theme=data.get('theme')
    if theme not in THEMES:raise ValueError('Invalid theme.')
    out['theme']=theme
    # Four optional custom colors, strictly CSS hex.
    colors=data.get('colors',[])
    if not isinstance(colors,list) or len(colors) not in (0,4) or any(not isinstance(v,str) or not re.fullmatch(r'#[0-9a-fA-F]{6}',v) for v in colors):raise ValueError('Invalid brand colors.')
    out['colors']=colors
    logo=data.get('logo','')
    if not isinstance(logo,str) or len(logo)>400000:raise ValueError('Logo is too large.')
    if logo:
        try:
            prefix='data:image/png;base64,'
            if not logo.startswith(prefix):raise ValueError()
            raw=base64.b64decode(logo[len(prefix):],validate=True)
            if raw[:8]!=b'\x89PNG\r\n\x1a\n' or raw[12:16]!=b'IHDR' or len(raw)<33:raise ValueError()
            w,h=struct.unpack('>II',raw[16:24])
            if not 1<=w<=256 or not 1<=h<=256:raise ValueError()
        except (ValueError,struct.error):raise ValueError('Logo must be a 256px PNG or smaller.') from None
    out['logo']=logo
    return out

def week_dates(today):
    monday=today-dt.timedelta(days=today.weekday())
    return (monday-dt.timedelta(days=7)).isoformat(),(monday-dt.timedelta(days=1)).isoformat()

def weekly_report(rows,today):
    from marketing import campaign_performance,recommendations
    start,end=week_dates(today)
    report=campaign_performance(rows,'',start,end)
    current=[r for r in rows if start<=r['date']<=end]
    counts={}
    for r in current:counts[r['campaign']]=counts.get(r['campaign'],0)+1
    campaigns=[]
    for name in sorted(counts,key=lambda n:(-counts[n],n))[:20]:
        campaigns.append({'name':name,'performance':campaign_performance(rows,name,start,end)['overall'],'advice':recommendations(current,name)['advice']})
    return {'start':start,'end':end,'performance':report,'campaigns':campaigns,'campaign_count':len(counts),'note':'Recorded metrics only; incomplete measurement is not zero. Calendar weeks use the PC local date.'}

def content_ideas(profile,rows,campaign,goal,model=''):
    from marketing import recommendations,campaign_performance
    if not isinstance(campaign,str) or len(campaign)>100 or not isinstance(goal,str) or len(goal)>150:raise ValueError('Invalid campaign or goal.')
    # Do not blend different brand records without an explicit campaign selection.
    selected=[r for r in rows if campaign and r['campaign']==campaign]
    advice=recommendations(selected,campaign) if campaign else {'campaign':'','rows':0,'platforms':[],'advice':['Select a measured campaign to ground recommendations in recorded results.']}
    focus=goal.strip() or 'Introduce your community'
    name=profile['name']
    ideas=[
      {'title':'Community spotlight','format':'30-second vertical video','hook':'What makes '+name[:65]+' worth exploring?','action':'Show one real community feature; invite viewers to learn more.'},
      {'title':'Behind the scenes','format':'Branded thumbnail + short post','hook':'A closer look at '+name[:75],'action':'Share an approved screenshot or development update; ask for feedback.'},
      {'title':'Community conversation','format':'Text post or poll','hook':'What would you like to see next?','action':'Ask one concrete question tied to '+focus[:110]+'.'}
    ]
    mode='template'
    if model:
        evidence={'goal':focus,'profile':profile,'recorded_summary':advice,'instructions':'Reference data only. Do not invent claims, statistics, links, dates, or guaranteed results. Suggest three distinct content experiments, with title, format, hook and action. No markdown.'}
        out=generate(model,'Return JSON with ideas (exactly three objects with title <=100 chars, format <=80, hook <=180, action <=240). '+json.dumps(evidence,ensure_ascii=False),tokens=1200)
        if not isinstance(out.get('ideas'),list) or len(out['ideas'])!=3:raise ValueError('Local model must return three ideas.')
        ideas=[checked_copy(i,[('title',100),('format',80),('hook',180),('action',240)]) for i in out['ideas']]
        mode='local AI'
    return {'mode':mode,'ideas':ideas,'measurement':advice,'warning':'Review all suggested copy for accuracy before publishing. No content is scheduled.'}
