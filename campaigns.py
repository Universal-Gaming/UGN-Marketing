"""Bounded, draft-only campaign planning and truthful reporting."""
import math,time,uuid
from collections import Counter

ANGLES=('Announcement','Feature spotlight','Behind the scenes','Helpful tip','Community question','Invitation','Weekly recap','Creator spotlight','Getting started','What to explore','Community highlight','Next steps','Reminder','Final recap','Audience FAQ','Feature walkthrough','Community challenge','Creator tips','Member appreciation','Practical example','Progress update','Discussion starter','Resource spotlight','Newcomer welcome','Project discovery','Community values','Share your feedback','Next week preview','Action checklist','Monthly recap')
# Three distinct phases; each day has a unique editorial angle.
ANGLES=ANGLES+tuple('Engagement: '+x for x in (
 'Audience poll','Member story','Creator Q&A','Useful resource','Community discussion','Behind the project','Tutorial','Quick tip','Feature use case','How to join','Community challenge','Feedback request','Progress snapshot','Problem and solution','Frequently asked question','Community rules','Team introduction','Showcase','Development journal','Community goals','Member support','Helpful reminder','Original screenshot','Feature comparison','Newcomer guide','Creator collaboration','Audience suggestions','Action prompt','Engagement review','Second month recap'))+tuple('Retention: '+x for x in (
 'Welcome returning members','Community milestone','Learning recap','Next goal','Member appreciation','Tips roundup','Feature deep dive','Feedback follow-up','Community traditions','Project progress','Best practices','Knowledge sharing','Creator showcase','Community spotlight','Helpful checklist','Join invitation','Common questions','Community feedback','Participation prompt','Resource roundup','Development update','Values spotlight','What comes next','Community thank you','Month highlights','Long-term goals','Share your experience','Invitation reminder','Quarterly review','Next campaign invitation'))
def brief_drafts(data,brands,platforms,validate):
    brand=data.get('brand');topic=data.get('topic','');goal=data.get('goal','');facts=data.get('facts','');cta=data.get('cta','')
    for value,limit,required in ((topic,80,True),(goal,120,True),(facts,600,True),(cta,100,False)):
        if not isinstance(value,str) or len(value)>limit or (required and not value.strip()):raise ValueError('Enter a topic, goal and verified facts within the field limits.')
    if brand not in brands:raise ValueError('Select a community.')
    b=brands[brand];days=data.get('days');start=data.get('start');targets=data.get('platforms')
    if type(days)!=int or not 3<=days<=90:raise ValueError('Choose 3–90 campaign drafts.')
    if type(start) not in (int,float) or not math.isfinite(start) or start<time.time()-60 or start+days*86400>=4102444800:raise ValueError('Choose a future campaign start.')
    if not isinstance(targets,list) or not targets or any(not isinstance(p,str) or p not in platforms for p in targets) or len(set(targets))!=len(targets):raise ValueError('Select distinct publishing destinations.')
    group=uuid.uuid4().hex
    result=[]
    for index,angle in enumerate(ANGLES[:days]):
        opening=[f'Introducing {topic.strip()}.',f'Explore {topic.strip()}.',f'A closer look at {topic.strip()}.',f'Here is something to know about {topic.strip()}.',f'What interests you most about {topic.strip()}?',f'You are invited to discover {topic.strip()}.',f'Catch up on {topic.strip()}.',f'Get to know {topic.strip()}.',f'Getting started with {topic.strip()}.',f'What will you explore in {topic.strip()}?',f'Community focus: {topic.strip()}.',f'Take the next step with {topic.strip()}.',f'A reminder about {topic.strip()}.',f'Wrapping up our focus on {topic.strip()}.'][index] if index<14 else f'{angle}: {topic.strip()}.'
        caption='\n\n'.join(x for x in (opening,facts.strip(),cta.strip(),b['site'],b['community'],b['tags']) if x)
        prompt=(b['prompt']+'\nCampaign topic: '+topic.strip()+'. Visual angle: '+angle+'. Use original imagery, no text or logos.')[:4000]
        vals=validate({'brand':brand,'title':(angle+' · '+topic.strip())[:100],'caption':caption[:1800],'prompt':prompt,'due':start+index*86400,'targets':[{'platform':p,'mode':'manual'} for p in targets]},brands)
        result.append(dict(id=uuid.uuid4().hex,created=time.time(),updated=time.time(),group_id=group,group_name=topic.strip(),group_goal=goal.strip(),**vals))
    return result

def campaign_reports(posts,snapshots):
    groups={}
    latest={}
    for s in snapshots:
        latest.setdefault((s.get('platform'),s.get('id')),s)
    for p in posts:
        gid=p.get('group_id')
        if not gid:continue
        g=groups.setdefault(gid,{'id':gid,'name':p['group_name'],'goal':p['group_goal'],'brand':p['brand'],'posts':[],'destinations':{},'public_posts':[]})
        g['posts'].append({'id':p['id'],'title':p['title'],'due':p['due'],'asset':bool(p['asset'])})
        for t in p['targets']:
            platform=t['platform'];statuses=g['destinations'].setdefault(platform,{})
            statuses[t['status']]=statuses.get(t['status'],0)+1
            receipt=t.get('receipt') or {}
            snap=latest.get((platform,receipt.get('id')))
            if snap:g['public_posts'].append({'title':p['title'],'platform':platform,'url':snap['url'],'checked_at':snap['checked_at'],'counts':snap['counts']})
    return sorted(groups.values(),key=lambda g:min(p['due'] for p in g['posts']),reverse=True)
