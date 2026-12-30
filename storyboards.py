"""Persistent, explicitly started sequential AI clip assembly, never publishes."""
import copy,json,threading,time,uuid
from pathlib import Path

TERMINAL={'complete','failed','cancelled'}
class Storyboards:
    def __init__(self,manager,start_worker=True):
        self.manager=manager;self.studio=manager.studio;self.path=manager.data/'storyboards.json'
        self.lock=threading.RLock();self.stop=threading.Event()
        self.items=json.loads(self.path.read_text(encoding='utf-8')) if self.path.exists() else []
        for p in self.items:
            if p['status'] in ('submitting','assembling'):
                p.update(status='failed',detail='Interrupted during scene submission or assembly. Existing clips remain in the gallery.')
        self.save()
        if start_worker:threading.Thread(target=self.run,daemon=True).start()
    def save(self):
        tmp=self.path.with_suffix('.tmp');tmp.write_text(json.dumps(self.items,ensure_ascii=False,indent=2),encoding='utf-8');tmp.replace(self.path)
    def snapshot(self):
        with self.lock:return copy.deepcopy(self.items)
    def create(self,data):
        title=data.get('title');scenes=data.get('scenes');aspect=data.get('aspect');frames=data.get('frames')
        if not isinstance(title,str) or not 1<=len(title.strip())<=100:raise ValueError('Name the storyboard.')
        if not isinstance(scenes,list) or not 2<=len(scenes)<=8 or any(not isinstance(v,str) or not 3<=len(v.strip())<=4000 for v in scenes):raise ValueError('Enter 2–8 original scene prompts.')
        if aspect not in ('wide','vertical','square') or type(frames)!=int or frames not in (33,49,65,81):raise ValueError('Choose an orientation and frame count.')
        if not self.studio.enabled:raise ValueError('Start UGN Marketing with the local video engine first.')
        if data.get('confirm') is not True:raise ValueError('Confirm local generation before starting.')
        with self.lock:
            if len(self.items)>=100:raise ValueError('Storyboard history limit reached; remove finished projects first.')
            if any(p['status'] not in TERMINAL for p in self.items):raise ValueError('One storyboard at a time on this computer.')
            p=dict(id=uuid.uuid4().hex,title=title.strip(),aspect=aspect,frames=frames,scenes=[dict(prompt=v.strip(),job_id=None) for v in scenes],status='queued',detail='Waiting to render',asset=None,created=time.time())
            self.items.append(p);self.save();return copy.deepcopy(p)
    def manage(self,data):
        with self.lock:
            p=next((p for p in self.items if p['id']==data.get('id')),None)
            if not p:raise ValueError('Unknown storyboard.')
            if data.get('action')=='remove':
                if p['status'] not in TERMINAL:raise ValueError('Cancel the active project first.')
                self.items.remove(p)
            elif data.get('action')=='cancel':
                if p['status'] in TERMINAL or p['status']=='assembling':raise ValueError('Cannot cancel a finished project or active assembly.')
                p.update(status='cancelled',detail='Cancelled; completed clips are retained.')
                for scene in p['scenes']:
                    if scene['job_id']:
                        try:self.studio.cancel(scene['job_id'])
                        except ValueError:pass
            else:raise ValueError('Unknown storyboard action.')
            self.save()
    def tick(self):
        if not self.studio.enabled:return
        assemble=None
        with self.lock:
            p=next((p for p in self.items if p['status'] not in TERMINAL),None)
            if not p or p['status']=='assembling':return
            ids=[]
            for i,scene in enumerate(p['scenes']):
                jid=scene['job_id']
                if jid:
                    with self.studio.lock:j=next((dict(j) for j in self.studio.jobs if j['id']==jid),None)
                    if not j or j['status'] in ('failed','cancelled'):
                        p.update(status='failed',detail=f'Scene {i+1} failed or was cancelled. Completed clips remain in your gallery.');self.save();return
                    if j['status']=='complete':ids.append('g:'+jid);continue
                    p.update(status='rendering',detail=f'Scene {i+1}/{len(p["scenes"])} · {j.get("stage",j["status"])}');self.save();return
                p.update(status='submitting',detail=f'Queueing scene {i+1}');self.save()
                try:
                    j=self.studio.submit({'prompt':scene['prompt'],'model':'t2v','preset':'draft','aspect':p['aspect'],'frames':p['frames'],'steps':20})
                    scene['job_id']=j['id'];p.update(status='rendering',detail=f'Scene {i+1}/{len(p["scenes"])} queued')
                except Exception:p.update(status='failed',detail='Local model or engine unavailable. Check Video Lab and try a new storyboard.')
                self.save();return
            p.update(status='assembling',detail='Joining completed scenes locally');self.save()
            assemble={'assets':ids,'title':p['title'],'aspect':p['aspect']}
        try:
            asset=self.manager.montage(assemble);update=dict(status='complete',detail='Promo ready. Review before attaching to a draft.',asset=asset)
        except Exception:update=dict(status='failed',detail='Assembly failed. All rendered scenes are retained; use the manual assembly tool.')
        with self.lock:p.update(update);self.save()
    def run(self):
        while not self.stop.is_set():
            try:self.tick()
            except Exception:pass
            self.stop.wait(3)
