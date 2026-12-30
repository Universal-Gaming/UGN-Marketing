"""Explicit loopback inventory and non-destructive integrity verification."""
import copy,json,shutil,threading,urllib.request
from pathlib import Path
import model_setup as setup
from models import FILES
from writing import NoRedirect
def groups(root):
    root=Path(root);models=root/'engine'/'ComfyUI'/'models'
    exe,whisper=setup.whisper_paths(root)
    shared=[(models/FILES[k][0],FILES[k][1]) for k in ('encoder','vae')]
    return {'whisper':[(exe,None),(whisper,setup.WHISPER_MODEL_SHA)],'image':[(models/'checkpoints'/'v1-5-pruned-emaonly.safetensors',setup.SD15_SHA)],'wan':shared+[(models/FILES['t2v'][0],FILES['t2v'][1])],'vace':shared+[(models/FILES['vace'][0],FILES['vace'][1])]}
def ollama_inventory():
    try:
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
        with opener.open('http://127.0.0.1:11434/api/tags',timeout=3) as r:data=json.loads(r.read(1024*1024))
        models=[]
        for m in data.get('models',[])[:100]:
            name=m.get('name',m.get('model',''));size=m.get('size')
            if isinstance(name,str) and 1<=len(name)<=100 and type(size)==int and size>=0:
                models.append({'name':name,'bytes':size,'local_candidate':size>=100_000_000 and not m.get('remote_host') and not m.get('remote_model') and 'cloud' not in name.lower()})
        return {'reachable':True,'models':models}
    except Exception:return {'reachable':False,'models':[]}
class ModelManager:
    def __init__(self,root):
        self.root=Path(root);self.lock=threading.Lock();self.result={'status':'idle','files':[]}
    def inventory(self,data=None):
        result=[]
        for name,files in groups(self.root).items():
            entries=[]
            for p,digest in files:
                exists=p.is_file() and not p.is_symlink()
                entries.append({'name':p.name,'present':exists,'bytes':p.stat().st_size if exists else 0,'pinned_checksum':bool(digest)})
            result.append({'id':name,'files':entries,'complete':all(e['present'] for e in entries)})
        with self.lock:verification=copy.deepcopy(self.result)
        return {'groups':result,'setup':setup.status(self.root),'free_bytes':shutil.disk_usage(self.root).free,'verification':verification,'ollama':ollama_inventory() if data and data.get('scan_local') is True else None,'note':'File presence is not integrity or hardware compatibility. Verification reads pinned files, never deletes or repairs them. Ollama inventory is an explicit local-only request; not a runtime model test.'}
    def verify(self,data):
        name=data.get('model');files=groups(self.root)
        if data.get('confirm') is not True or name not in files:raise ValueError('Choose a pinned model group and confirm verification.')
        if not setup.LOCK.acquire(blocking=False):raise ValueError('Another model installation or verification is active.')
        with self.lock:self.result={'status':'checking','group':name,'files':[]}
        def work():
            try:
                for p,digest in files[name]:
                    if not p.is_file() or p.is_symlink():status='missing'
                    elif not digest:status='present; no individual pinned hash'
                    else:status='verified' if setup.sha(p)==digest else 'checksum mismatch'
                    with self.lock:self.result['files'].append({'name':p.name,'status':status})
                with self.lock:self.result['status']='complete'
            except Exception:
                with self.lock:self.result['status']='failed'
            finally:setup.LOCK.release()
        threading.Thread(target=work,daemon=True).start()
        return {'status':'checking','group':name}
