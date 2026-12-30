"""Portable installation-local community profiles. No default accounts."""
import json, re, uuid
from pathlib import Path
from urllib.parse import urlsplit

def load_profiles(data):
    path=Path(data)/'profiles.json'
    if not path.exists(): return {}
    result=json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(result,dict): raise ValueError('Invalid local profile file.')
    return result

def save_profiles(data,profiles):
    path=Path(data)/'profiles.json'
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(profiles,ensure_ascii=False,indent=2),encoding='utf-8')
    tmp.replace(path)

def profile_values(payload):
    if not isinstance(payload,dict): raise ValueError('Invalid profile.')
    values={}
    for key,limit in {'name':80,'site':400,'community':400,'tags':200,'starter':700,'prompt':2000}.items():
        v=payload.get(key,'')
        if not isinstance(v,str) or len(v)>limit:raise ValueError(f'{key} must be at most {limit} characters.')
        values[key]=v.strip()
    if not values['name'] or not values['starter']:raise ValueError('Community name and description are required.')
    for key in ('site','community'):
        if values[key]:
            p=urlsplit(values[key])
            if p.scheme not in ('https','http') or not p.hostname or p.username or p.password or any(c.isspace() for c in values[key]):raise ValueError('Use a valid HTTP(S) link.')
    if not values['prompt']:values['prompt']='Original cinematic promotional scene for '+values['name']+', smooth motion, strong lighting, no text or logos.'
    return values

def profile_id():return uuid.uuid4().hex
