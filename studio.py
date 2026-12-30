"""Private local API, persistent jobs and sequential ComfyUI orchestration."""
from __future__ import annotations
import base64, binascii, json, mimetypes, os, re, secrets, shutil, subprocess, threading, time, uuid, urllib.error, urllib.request, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs, unquote
from models import FPS, MODELS, PRESETS, graph, model_ready
from images import checkpoints,validate_image,image_graph
ENGINE='http://127.0.0.1:8189'
HOST='127.0.0.1'; PORT=7861
MAX_BODY=14*1024*1024
TERMINAL={'complete','failed','cancelled'}
DEFAULT_NEG='blurry, distorted anatomy, jitter, flickering, low quality, text, watermark'

def req(path, payload=None, timeout=8):
    body=None if payload is None else json.dumps(payload).encode()
    r=urllib.request.Request(ENGINE+path,data=body,headers={'Content-Type':'application/json'})
    try:
        with urllib.request.urlopen(r,timeout=timeout) as response: return json.load(response)
    except urllib.error.HTTPError as e:
        msg=e.read().decode('utf-8','replace')
        raise RuntimeError(f'Engine returned HTTP {e.code}: {msg[:1500]}') from e

def validate(payload):
    if not isinstance(payload,dict): raise ValueError('Expected a JSON object.')
    prompt=payload.get('prompt','');negative=payload.get('negative',DEFAULT_NEG)
    if not isinstance(prompt,str) or not 3<=len(prompt.strip())<=4000: raise ValueError('Prompt must be 3–4000 characters.')
    if not isinstance(negative,str) or len(negative)>2000: raise ValueError('Negative prompt exceeds 2000 characters.')
    model=payload.get('model','t2v');preset=payload.get('preset','draft');aspect=payload.get('aspect','wide')
    if model not in MODELS or preset not in PRESETS or aspect not in ('wide','vertical','square'): raise ValueError('Invalid model, preset or orientation.')
    pr=PRESETS[preset];width,height=pr['dimensions'][aspect]
    frames=payload.get('frames',pr['frames']);steps=payload.get('steps',pr['steps'])
    if type(frames)!=int or frames not in (17,33,49,65,81): raise ValueError('Select an available frame count.')
    if type(steps)!=int or not 10<=steps<=40: raise ValueError('Steps must be between 10 and 40.')
    seed=payload.get('seed')
    if seed in (None,''): seed=secrets.randbelow(2**31)
    else:
        if not isinstance(seed,(str,int)) or isinstance(seed,bool) or not str(seed).isdigit(): raise ValueError('Seed must be a non-negative integer.')
        seed=int(seed)
        if not 0<=seed<=2**53-1: raise ValueError('Seed out of range.')
    # Large clips can exhaust memory. Keep high-resolution preset deliberately short.
    if preset=='480p' and frames>33: raise ValueError('480p is limited to 33 frames in this laptop profile.')
    if model=='vace' and frames>33: raise ValueError('Reference video is limited to 33 frames in this laptop profile.')
    return dict(id=uuid.uuid4().hex,prompt=prompt.strip(),negative=negative,model=model,preset=preset,aspect=aspect,width=width,height=height,frames=frames,steps=steps,seed=seed,fps=FPS,created=time.time(),status='queued',stage='Waiting for render engine',progress=0)

def safe_reference(data, dest):
    if not isinstance(data,str): raise ValueError('Choose a JPG or PNG reference image.')
    m=re.fullmatch(r'data:image/(png|jpeg);base64,([A-Za-z0-9+/=\s]+)',data)
    if not m: raise ValueError('Reference must be a JPG or PNG.')
    try: raw=base64.b64decode(m[2],validate=True)
    except (ValueError,binascii.Error): raise ValueError('Reference did not decode.')
    if len(raw)>8*1024*1024: raise ValueError('Reference image exceeds 8 MB.')
    # Re-encode and resize to remove metadata and avoid sending oversized input to the model.
    from PIL import Image, ImageOps
    from io import BytesIO
    with Image.open(BytesIO(raw)) as img:
        if img.format not in ('PNG','JPEG') or img.width*img.height>24_000_000: raise ValueError('Use a PNG/JPEG under 24 megapixels.')
        img=ImageOps.exif_transpose(img).convert('RGB');img.thumbnail((1280,1280));dest.parent.mkdir(parents=True,exist_ok=True);img.save(dest,'PNG')
    return dest.name

def encode_frames(paths, target):
    if not paths or not all(p.is_file() for p in paths): raise RuntimeError('Engine did not return a complete frame sequence.')
    target.parent.mkdir(parents=True,exist_ok=True)
    from dependencies import ffmpeg_path
    ffmpeg=ffmpeg_path()
    # Fixed safe filenames with contiguous numbering, independent of ComfyUI counters.
    import tempfile
    with tempfile.TemporaryDirectory(prefix='encode-',dir=target.parent) as tmp:
        d=Path(tmp)
        for i,p in enumerate(paths):
            q=d/f'{i:05d}.png'
            try: os.link(p,q)
            except OSError: shutil.copyfile(p,q)
        out=target.with_suffix('.partial.mp4')
        try:
            subprocess.run([ffmpeg,'-hide_banner','-loglevel','error','-y','-framerate',str(FPS),'-i',str(d/'%05d.png'),'-c:v','libx264','-preset','fast','-crf','19','-pix_fmt','yuv420p','-movflags','+faststart','-an',str(out)],check=True,timeout=600)
            if out.stat().st_size<100: raise RuntimeError('MP4 encoding produced an empty file.')
            out.replace(target)
        finally:
            if out.exists(): out.unlink()
    return target

class Studio:
    def __init__(self,root,comfy,engine_enabled=True):
        self.root=Path(root);self.comfy=Path(comfy);self.enabled=engine_enabled
        self.data=self.root/'data';self.data.mkdir(exist_ok=True)
        self.output=self.data/'videos';self.output.mkdir(exist_ok=True)
        self.db=self.data/'jobs.json';self.lock=threading.RLock();self.wake=threading.Event();self.stop=False
        self.token=secrets.token_urlsafe(32)
        self.jobs=json.loads(self.db.read_text(encoding='utf8')) if self.db.exists() else []
        for j in self.jobs:
            if j['status']=='running': j.update(status='failed',stage='Interrupted by application restart',error='Start this render again.')
        self.save()
        self.worker=threading.Thread(target=self.work,daemon=True)
        self.worker.start()

    def save(self):
        t=self.db.with_suffix('.tmp');t.write_text(json.dumps(self.jobs,ensure_ascii=False,indent=2),encoding='utf-8');t.replace(self.db)

    def update(self,j,**values):
        with self.lock:
            j.update(values);self.save()

    def status(self):
        installed={m:model_ready(self.comfy,m) for m in MODELS}
        ready=False;gpu=None
        if self.enabled:
            try:
                s=req('/system_stats',timeout=2);ready=True
                d=next((x for x in s.get('devices',[]) if 'cuda' in str(x.get('type','')).lower()),None)
                if d: gpu={'name':d.get('name','NVIDIA GPU'),'vram':round(d.get('vram_total',0)/1024**3,1),'free':round(d.get('vram_free',0)/1024**3,1)}
            except Exception: pass
        return dict(ready=ready,installed=installed,gpu=gpu,preview=not self.enabled,token=self.token,disk=round(shutil.disk_usage(self.root).free/1e9,1))

    def submit(self,payload):
        j=validate(payload)
        if not self.enabled: raise ValueError('Interface Preview cannot generate video. Run Install Video Engine.cmd, then Start UGN Marketing with Video.cmd.')
        if not model_ready(self.comfy,j['model']): raise ValueError('Model files are missing. Run the matching installer.')
        try: req('/system_stats',timeout=3)
        except Exception: raise ValueError('Local engine unavailable. Restart UGN Marketing and check data/engine.log.')
        if j['model']=='vace':
            path=self.comfy/'input'/f'ugn_{j["id"]}.png'
            j['reference']=safe_reference(payload.get('reference'),path)
        with self.lock:
            self.jobs.append(j);self.save();self.wake.set()
        return dict(j)

    def submit_image(self,payload):
        if not self.enabled:raise ValueError('Start UGN Marketing with Video.cmd to use the local GPU engine.')
        j=validate_image(payload,self.comfy)
        try:req('/system_stats',timeout=3)
        except Exception:raise ValueError('Local GPU engine unavailable. Restart the app and check data/engine.log.')
        with self.lock:self.jobs.append(j);self.save();self.wake.set()
        return dict(j)

    def submit_image_batch(self,data):
        if data.get('confirm') is not True:raise ValueError('Confirm local image generation.')
        if not self.enabled:raise ValueError('Start UGN Marketing with Video.cmd to use the local GPU engine.')
        prompts=data.get('prompts')
        if not isinstance(prompts,list) or not 2<=len(prompts)<=6:raise ValueError('Choose 2–6 marketing image prompts.')
        jobs=[validate_image({'prompt':p,'checkpoint':data.get('checkpoint'),'negative':data.get('negative',''),'aspect':data.get('aspect','square'),'steps':data.get('steps',20)},self.comfy) for p in prompts]
        try:req('/system_stats',timeout=3)
        except Exception:raise ValueError('Local GPU engine unavailable.')
        with self.lock:
            if sum(j['status'] in ('queued','running') for j in self.jobs)+len(jobs)>20:raise ValueError('Local render queue limit is 20 active jobs.')
            self.jobs.extend(jobs);self.save();self.wake.set()
        return [dict(j) for j in jobs]

    def cancel(self,id):
        with self.lock:
            j=next((x for x in self.jobs if x['id']==id),None)
            if not j: raise ValueError('Unknown job.')
            if j['status']=='queued': j.update(status='cancelled',stage='Cancelled',progress=0)
            elif j['status']=='running':
                if j.get('stage')=='Encoding MP4': raise ValueError('Video is already encoding. Wait for it to finish.')
                j.update(cancel_requested=True,stage='Cancellation requested')
            else: raise ValueError('Job already finished.')
            self.save()
        self.wake.set()

    def work(self):
        while not self.stop:
            self.wake.wait(1);self.wake.clear()
            if not self.enabled: continue
            while not self.stop:
                with self.lock:
                    j=next((x for x in self.jobs if x['status']=='queued'),None)
                    if j is None: break
                    j.update(status='running',stage='Preparing models',started=time.time());self.save()
                try: self.render(j)
                except Exception as e:
                    cancelled=j.get('cancel_requested',False)
                    self.update(j,status='cancelled' if cancelled else 'failed',stage='Cancelled' if cancelled else 'Render failed',error=str(e)[:1800],finished=time.time())
                finally:
                    self.update(j,cancel_requested=False)

    def render(self,j):
        pid=str(uuid.uuid4()); client=str(uuid.uuid4()); ws=None; sent_interrupt=False
        try:
            try:
                import websocket
                ws=websocket.create_connection(f'ws://127.0.0.1:8189/ws?clientId={client}',timeout=1, suppress_origin=True)
            except Exception: ws=None
            if j.get('cancel_requested'): raise RuntimeError('Cancelled before submission.')
            result=req('/prompt',{'prompt':image_graph(j) if j.get('kind')=='image' else graph(j),'client_id':client,'prompt_id':pid},timeout=30)
            pid=result['prompt_id']; self.update(j,engine_id=pid,stage='Loading models / sampling')
            started=time.monotonic(); last_history=0; offline=0
            while not self.stop:
                if j.get('cancel_requested') and not sent_interrupt:
                    req('/interrupt',{},timeout=5);req('/queue',{'delete':[pid]},timeout=5);sent_interrupt=True
                if ws:
                    try:
                        raw=ws.recv()
                        if isinstance(raw,str):
                            msg=json.loads(raw);d=msg.get('data',{})
                            if d.get('prompt_id') in (pid,None) and not j.get('cancel_requested'):
                                if msg.get('type')=='progress' and d.get('max',0)>0 and str(d.get('node','9'))=='9':
                                    self.update(j,stage=f'Sampling step {d["value"]} / {d["max"]}',progress=min(87,round(10+77*d['value']/d['max'])))
                                elif msg.get('type')=='executing':
                                    node=str(d.get('node'))
                                    stage={'1':'Loading VAE','2':'Loading text encoder','5':'Encoding prompt','6':'Encoding exclusions','7':'Loading reference','8':'Preparing video latent','9':'Sampling image' if j.get('kind')=='image' else 'Sampling video','11':'Decoding output','12':'Saving output'}.get(node)
                                    if stage: self.update(j,stage=stage,progress=max(j['progress'],90 if node in ('11','12') else 3))
                    except Exception as e:
                        if type(e).__name__ not in ('WebSocketTimeoutException','TimeoutError'): ws.close();ws=None
                else: time.sleep(0.7)
                if time.monotonic()-last_history<2: continue
                last_history=time.monotonic()
                try:
                    h=req('/history/'+pid,timeout=5).get(pid);offline=0
                    if h: break
                    if sent_interrupt:
                        q=req('/queue',timeout=5)
                        if not any(len(x)>1 and x[1]==pid for x in q.get('queue_running',[])+q.get('queue_pending',[])): raise RuntimeError('Cancelled.')
                except (OSError,urllib.error.URLError):
                    offline+=1
                    if offline>=6: raise RuntimeError('Local engine stopped responding. Check data/engine.log.')
                if time.monotonic()-started>12*3600:
                    req('/interrupt',{},timeout=5);raise RuntimeError('Render timed out after 12 hours.')
            else: raise RuntimeError('Studio closed.')
            if j.get('cancel_requested'): raise RuntimeError('Cancelled.')
            status=h.get('status',{});outputs=h.get('outputs',{})
            if status.get('status_str')=='error':
                messages=status.get('messages',[])
                raise RuntimeError('ComfyUI render error: '+str(messages)[-1500:])
            items=outputs.get('12',{}).get('images',[])
            if not items: raise RuntimeError('Engine completed without frames. Check data/engine.log.')
            outroot=(self.comfy/'output'/'ugn'/j['id']).resolve()
            paths=[]
            for i in items:
                path=(self.comfy/'output'/i.get('subfolder','')/i['filename']).resolve()
                if not path.is_relative_to(outroot) or path.suffix.lower()!='.png': raise RuntimeError('Unexpected engine output path.')
                paths.append(path)
            if j.get('kind')=='image':
                target=self.output/(j['id']+'.png');tmp=target.with_suffix('.partial.png');shutil.copyfile(paths[0],tmp);tmp.replace(target)
                for p in paths:p.unlink()
                try:outroot.rmdir()
                except OSError:pass
                self.update(j,status='complete',stage='Ready',progress=100,finished=time.time(),image=f'/media/{j["id"]}.png')
                return
            self.update(j,stage='Encoding MP4',progress=95)
            target=self.output/(j['id']+'.mp4');encode_frames(paths,target)
            # Keep a thumbnail, remove temporary frames only after successful export.
            shutil.copyfile(paths[0],self.output/(j['id']+'.png'))
            for p in paths: p.unlink()
            try: outroot.rmdir()
            except OSError: pass
            self.update(j,status='complete',stage='Ready',progress=100,finished=time.time(),video=f'/media/{j["id"]}.mp4',thumbnail=f'/media/{j["id"]}.png',actual_frames=len(paths))
        finally:
            if ws:
                try: ws.close()
                except Exception: pass

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def host_ok(self): return self.headers.get('Host','') in (f'{HOST}:{self.server.server_port}',f'localhost:{self.server.server_port}')
    def json(self,code,payload):
        body=json.dumps(payload,ensure_ascii=False).encode('utf-8')
        self.send_response(code);self.send_header('Content-Type','application/json; charset=utf-8');self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
    def do_GET(self):
        if not self.host_ok(): return self.json(403,{'error':'Local access only.'})
        path=urlsplit(self.path).path;s=self.server.studio
        if path=='/api/dependencies':
            from dependencies import status
            return self.json(200,status())
        if path=='/api/status': return self.json(200,s.status())
        marketing=getattr(self.server,'marketing',None)
        if path=='/api/models/setup':
            from model_setup import status
            return self.json(200,status(s.root))
        if marketing and path=='/api/marketing/state':return self.json(200,marketing.snapshot())
        if marketing and path=='/api/marketing/recommendations':
            from marketing import recommendations
            try:return self.json(200,recommendations(marketing.snapshot()['metrics'],parse_qs(urlsplit(self.path).query).get('campaign',[''])[0]))
            except ValueError as e:return self.json(400,{'error':str(e)})
        if path=='/api/jobs':
            with s.lock: return self.json(200,{'jobs':[j for j in reversed(s.jobs) if j.get('kind')!='image']})
        if path=='/api/images':
            with s.lock:return self.json(200,{'jobs':[j for j in reversed(s.jobs) if j.get('kind')=='image'],'checkpoints':checkpoints(s.comfy),'engine_enabled':s.enabled})
        social=getattr(self.server,'social',None)
        strategy=getattr(self.server,'strategy',None)
        if strategy and path=='/api/strategy/state':return self.json(200,strategy.snapshot())
        if strategy and path=='/api/strategy/health':return self.json(200,strategy.health())
        controller=getattr(self.server,'controller',None)
        if controller and path=='/api/control/state':return self.json(200,controller.snapshot())
        automation=getattr(self.server,'automation',None)
        if automation and path=='/api/workflow/state':return self.json(200,automation.snapshot())
        if automation and re.fullmatch(r'/workflow-asset/[0-9a-f]{32}\.(png|mp4)',path):
            try:
                file=automation.asset_path(path.rsplit('/',1)[1].split('.')[0])
                if file and file.suffix==Path(path).suffix:return self.file(file)
            except ValueError:pass
            return self.json(404,{'error':'Library asset unavailable.'})
        if path=='/api/command/state' and getattr(self.server,'command_center',None):return self.json(200,self.server.command_center.snapshot())
        if social and path=='/api/social/production':return self.json(200,social.production_snapshot())
        if social and path=='/api/social/creative-batches':return self.json(200,{'batches':social.creative_batches()})
        if social and path=='/api/social/state':return self.json(200,social.snapshot())
        if social and path=='/api/social/voices':
            from narration import voices
            return self.json(200,{'voices':voices()})
        if social and re.fullmatch(r'/creative-batch/[0-9a-f]{32}\.zip',path):return self.file(social.exports/('creative-'+path.rsplit('/',1)[1]),attachment=True)
        if social and re.fullmatch(r'/narration/[0-9a-f]{32}\.(wav|srt)',path):return self.file(social.narrations/path.rsplit('/',1)[-1],attachment=True)
        if social and path=='/api/social/reports':
            from campaigns import campaign_reports
            snaps=marketing.snapshot()['public_stats'] if marketing else []
            return self.json(200,{'groups':campaign_reports(social.snapshot()['posts'],snaps)})
        boards=getattr(self.server,'storyboards',None)
        if boards and path=='/api/storyboards':return self.json(200,{'projects':boards.snapshot(),'engine_available':s.enabled,'vace_ready':model_ready(s.comfy,'vace')})
        if social and path=='/api/social/export':
            try:
                params=parse_qs(urlsplit(self.path).query)
                return self.file(social.export(params.get('id',[''])[0],params.get('platform',['all'])[0]),attachment=True)
            except ValueError as e:return self.json(400,{'error':str(e)})
        if social and re.fullmatch(r'/creative-thumb/[0-9a-f]{32}\.png',path):return self.file(social.exports/('thumbnail-'+path.rsplit('/',1)[1]))
        if social and re.fullmatch(r'/social-media/[0-9a-f]{32}\.mp4',path):
            return self.file(social.uploads/path.rsplit('/',1)[1])
        if path in ('/','/index.html','/style.css','/app.js','/social.js','/social.css','/marketing.js','/marketing.css','/image-lab.js','/campaign-studio.js','/dependencies.js','/growth-lab.js','/production.js','/preview15.js','/preview16.js','/preview17.js','/preview18.js','/preview19.js','/preview20.js','/preview21.js','/preview22.js','/preview23.js','/workspace.css'):
            file=s.root/'web'/('index.html' if path=='/' else path[1:])
            return self.file(file)
        if re.fullmatch(r'/media/[0-9a-f]{32}\.(mp4|png)',path):
            return self.file(s.output/path.rsplit('/',1)[1])
        return self.json(404,{'error':'Not found.'})
    def file(self,p,attachment=False):
        if not p.is_file(): return self.json(404,{'error':'File not found.'})
        size=p.stat().st_size;start=0;end=size-1;r=self.headers.get('Range')
        if r:
            m=re.fullmatch(r'bytes=(\d*)-(\d*)',r)
            if not m or not (m[1] or m[2]): return self.send_error(416)
            if m[1]: start=int(m[1]);end=min(end,int(m[2])) if m[2] else end
            else: start=max(0,size-int(m[2]))
            if start>end or start>=size: return self.send_error(416)
        self.send_response(206 if r else 200);self.send_header('Content-Type',mimetypes.guess_type(p.name)[0] or 'application/octet-stream')
        if attachment:self.send_header('Content-Disposition',f'attachment; filename="{p.name}"')
        self.send_header('X-Content-Type-Options','nosniff');self.send_header('Content-Length',str(end-start+1));self.send_header('Accept-Ranges','bytes')
        if r:self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
        self.send_header('Content-Security-Policy',"default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; connect-src 'self'; object-src 'none'; frame-ancestors 'none'")
        self.end_headers()
        try:
            with p.open('rb') as f:
                f.seek(start);remaining=end-start+1
                while remaining>0:
                    chunk=f.read(min(1024*1024,remaining))
                    if not chunk: break
                    self.wfile.write(chunk);remaining-=len(chunk)
        except (BrokenPipeError,ConnectionResetError): pass
    def do_POST(self):
        s=self.server.studio
        if not self.host_ok() or self.headers.get('X-UGN-Token')!=s.token: return self.json(403,{'error':'Local request token required.'})
        social=getattr(self.server,'social',None)
        if social and self.path=='/api/social/import':
            try:
                if self.headers.get('Content-Type','').split(';')[0]!='application/octet-stream':raise ValueError('Expected MP4 upload.')
                length=int(self.headers.get('Content-Length','0'))
                asset=social.import_video(unquote(self.headers.get('X-UGN-Filename','Video.mp4')),self.rfile,length)
                return self.json(201,{'asset':asset})
            except (ValueError,OSError) as e:return self.json(400,{'error':str(e)})
        if self.headers.get('Content-Type','').split(';')[0]!='application/json': return self.json(415,{'error':'Expected JSON.'})
        try:
            length=int(self.headers.get('Content-Length','0'))
            if not 0<length<=MAX_BODY: raise ValueError('Invalid request size.')
            data=json.loads(self.rfile.read(length))
            if self.path=='/api/models/setup':
                from model_setup import start
                return self.json(202,start(data.get('model'),data.get('confirm'),s.root))
            if self.path=='/api/dependencies/install':
                from dependencies import start
                return self.json(202,start(data.get('confirm')))
            intel=getattr(self.server,'intelligence',None)
            if intel and self.path.startswith('/api/intelligence/'):
                action=self.path.rsplit('/',1)[-1]
                methods={'state':intel.snapshot,'competitor':intel.competitor_scan,'plan-preview':intel.plan_preview,'plan-apply':intel.plan_apply,'budget':intel.budget,'compare':intel.compare,'report':intel.report,'report-settings':intel.report_settings,'motion':intel.motion,'diagnostics':intel.diagnostics}
                if action in methods:return self.json(200,methods[action](data))
                return self.json(404,{'error':'Unknown intelligence action.'})
            growth=getattr(self.server,'growth',None)
            if growth and self.path.startswith('/api/growth22/'):
                action=self.path.rsplit('/',1)[-1]
                methods={'audience':growth.audience,'forecast':growth.forecast,'schedule-preview':growth.schedule_preview,'schedule-apply':growth.schedule_apply,'variations':growth.variations,'variants-apply':growth.variants_apply,'template-save':growth.template_save,'template-render':growth.template_render,'dashboard':growth.dashboard,'models':self.server.model_manager.inventory,'verify-model':self.server.model_manager.verify}
                if action in methods:return self.json(200,methods[action](data))
                return self.json(404,{'error':'Unknown growth action.'})
            strategy=getattr(self.server,'strategy',None)
            if strategy and self.path.startswith('/api/strategy/'):
                action=self.path.rsplit('/',1)[-1]
                methods={'analytics':strategy.analytics,'import-preview':strategy.import_preview,'import-apply':strategy.import_apply,'score':strategy.score,'recommend':strategy.recommend,'strategy':strategy.strategy,'pipeline-save':strategy.save_pipeline,'pipeline-run':strategy.run_pipeline,'pipeline-remove':strategy.remove}
                if action in methods:return self.json(200,methods[action](data))
                return self.json(404,{'error':'Unknown strategy action.'})
            controller=getattr(self.server,'controller',None)
            if controller and self.path.startswith('/api/control/'):
                action=self.path.rsplit('/',1)[-1]
                methods={'optimize':controller.optimize,'audit':controller.audit,'agent-save':controller.save_agent,'agent-run':controller.run,'agent-remove':controller.remove_agent,'dashboard':controller.dashboard,'review-request':controller.request_review,'review-decide':controller.decide,'clone-preview':controller.clone_preview,'clone':controller.clone,'backup-export':controller.export_backup,'backup-restore':controller.restore}
                if action in methods:return self.json(200,methods[action](data))
                return self.json(404,{'error':'Unknown control action.'})
            automation=getattr(self.server,'automation',None)
            if automation and self.path.startswith('/api/workflow/'):
                action=self.path.rsplit('/',1)[-1]
                methods={'recommend':automation.recommend,'report':automation.report,'segment-save':automation.segment_save,'segments':automation.segment_view,'brand-check':automation.check,'recycle':automation.recycle,'recycle-create':automation.recycle_create,'asset-add':automation.asset_add,'ad':automation.ad,'save':automation.save_workflow,'run':automation.run_workflow,'remove':automation.remove}
                if action in methods:return self.json(200,methods[action](data))
                return self.json(404,{'error':'Unknown workflow action.'})
            command=getattr(self.server,'command_center',None)
            if command and self.path.startswith('/api/command/'):
                action=self.path.rsplit('/',1)[-1]
                methods={'observation':command.add_observation,'posting-slots':command.posting_slots,'plan':command.plan,'ab-create':command.create_ab,'ab-record':command.record_ab,'competitor':command.compare_strategy,'dashboard':command.dashboard,'calendar-preview':command.calendar_preview,'calendar-apply':command.calendar_apply,'queue-add':command.enqueue}
                if action in methods:return self.json(200,methods[action](data))
                if action=='observation-remove':command.remove_observation(data);return self.json(200,{'ok':True})
                if action=='queue-manage':command.queue_manage(data);return self.json(200,{'ok':True})
                return self.json(404,{'error':'Unknown command action.'})
            marketing=getattr(self.server,'marketing',None)
            if marketing and self.path.startswith('/api/marketing/'):
                action=self.path.rsplit('/',1)[-1]
                if action=='compare-pages':return self.json(200,marketing.compare(data.get('primary'),data.get('competitors')))
                if action=='monthly-report':return self.json(200,marketing.monthly_report(refresh=True))
                if action=='campaign-template-save':
                    if not social:raise ValueError('Community unavailable.')
                    from growth_lab import campaign_template
                    from social import PLATFORMS,validate
                    with social.lock:values=campaign_template(data,social.brands,PLATFORMS,validate)
                    return self.json(201,marketing.save_campaign_template(values))
                if action=='campaign-template-remove':
                    marketing.remove_campaign_template(data.get('id'));return self.json(200,{'ok':True})
                if action in ('assistant','hashtags'):
                    if not social:raise ValueError('Community unavailable.')
                    from growth_lab import assistant,hashtags
                    with social.lock:profile=dict(social.brands[data.get('brand')])
                    if action=='hashtags':return self.json(200,hashtags(profile,data.get('topic',''),data.get('platform')))
                    model=data.get('model','')
                    if model and data.get('local_only_confirm') is not True:raise ValueError('Confirm Ollama cloud features are disabled.')
                    if not social.ai_lock.acquire(blocking=False):raise ValueError('Another local writing task is running.')
                    try:result=assistant(profile,data.get('question',''),data.get('campaign',''),marketing.snapshot()['metrics'],model)
                    finally:social.ai_lock.release()
                    return self.json(200,result)
                if action=='brand-kit':
                    brand=data.get('brand')
                    if not social or brand not in social.brands:raise ValueError('Choose a saved community.')
                    return self.json(200,marketing.save_kit(brand,data))
                if action=='weekly-report':
                    return self.json(200,marketing.weekly_report(refresh=True))
                if action=='content-ideas':
                    from growth import content_ideas
                    if not social:raise ValueError('Community unavailable.')
                    with social.lock:profile=dict(social.brands[data.get('brand')])
                    model=data.get('model','')
                    if model and data.get('local_only_confirm') is not True:raise ValueError('Confirm Ollama cloud features are disabled.')
                    if not isinstance(model,str):raise ValueError('Invalid model.')
                    return self.json(200,content_ideas(profile,marketing.snapshot()['metrics'],data.get('campaign',''),data.get('goal',''),model))
                if action=='optimize':
                    from campaign17 import optimize
                    if social and not social.ai_lock.acquire(blocking=False):raise ValueError('Another local AI task is running.')
                    try:return self.json(200,optimize(marketing.snapshot()['metrics'],data))
                    finally:
                        if social:social.ai_lock.release()
                if action=='advanced-dashboard':
                    from marketing import advanced_dashboard
                    return self.json(200,advanced_dashboard(marketing.snapshot()['metrics'],data.get('campaign',''),data.get('start'),data.get('end'),data.get('platform','')))
                if action=='performance':
                    from marketing import campaign_performance
                    return self.json(200,campaign_performance(marketing.snapshot()['metrics'],data.get('campaign',''),data.get('start'),data.get('end')))
                if action=='audit':return self.json(200,marketing.run_audit(data.get('url')))
                if action=='public-stats':return self.json(200,marketing.public_stats(data))
                if action=='link':return self.json(200,{'url':marketing.link(data)})
                if action=='metric':marketing.record([data])
                elif action=='import':
                    from marketing import csv_rows
                    marketing.record(csv_rows(data.get('csv')))
                elif action=='remove-metric':marketing.remove(data)
                elif action=='design':marketing.design(data)
                elif action=='forget-stats-key':marketing.forget_stats_key()
                elif action=='watch-add':marketing.add_watch(data)
                elif action=='watch-manage':marketing.manage_watch(data)
                elif action not in ('metric','import'):return self.json(404,{'error':'Unknown marketing action.'})
                return self.json(200,marketing.snapshot())
            boards=getattr(self.server,'storyboards',None)
            if boards and self.path=='/api/storyboards':return self.json(201,{'project':boards.create(data)})
            if boards and self.path=='/api/storyboards/manage':boards.manage(data);return self.json(200,{'ok':True})
            if social and self.path.startswith('/api/social/'):

                action=self.path.rsplit('/',1)[-1]
                if action=='video-understand':return self.json(200,social.video_understand(data))
                if action in ('repurpose','produce-campaign'):
                    marketing=getattr(self.server,'marketing',None);kit=marketing.snapshot().get('brand_kits',{}).get(data.get('brand'),{}) if marketing else {}
                    return self.json(201,social.campaign_package(data,kit,action=='produce-campaign'))
                if action=='brand-voice':return self.json(200,social.save_brand_voice(data))
                if action in ('brand-copy','compose-scenes'):
                    marketing=getattr(self.server,'marketing',None)
                    kit=marketing.snapshot().get('brand_kits',{}).get(data.get('brand'),{}) if marketing else {}
                    return self.json(200,social.creative_brief(data,kit,action))
                if action=='highlights':return self.json(201,social.highlights(data))
                if action=='animated-captions':return self.json(201,social.animated_captions(data))
                if action=='auto-produce':return self.json(201,social.auto_produce(data))
                if action=='transcribe':return self.json(201,social.transcribe_video(data))
                if action=='resize-all':return self.json(201,social.resize_all(data))
                if action=='move-draft':return self.json(200,social.move_draft(data))
                if action=='script-save':
                    from production import script_values
                    return self.json(201,social.save_production('scripts',dict(script_values(data),mode='edited')))
                if action in ('script-write','strategy-plan'):
                    from production import make_script,strategy
                    with social.lock:profile=dict(social.brands[data.get('brand')])
                    model=data.get('model','')
                    if model and data.get('local_only_confirm') is not True:raise ValueError('Confirm Ollama cloud features are disabled.')
                    if not social.ai_lock.acquire(blocking=False):raise ValueError('Another local writing task is running.')
                    try:
                        if action=='script-write':result=make_script(profile,data.get('topic'),data.get('facts'),data.get('cta'),model);kind='scripts'
                        else:
                            marketing=getattr(self.server,'marketing',None)
                            result=strategy(profile,data.get('brand'),data.get('goal'),data.get('facts'),data.get('cta'),data.get('topic'),data.get('campaign',''),marketing.snapshot()['metrics'] if marketing else [],data.get('platforms'),model,data.get('days',7));kind='strategies'
                    finally:social.ai_lock.release()
                    return self.json(201,social.save_production(kind,result))
                if action=='strategy-create':return self.json(201,{'posts':social.strategy_create(data)})
                if action=='timeline-save':return self.json(201,social.save_timeline(data))
                if action=='timeline-render':return self.json(201,{'asset':social.timeline_render(data)})
                if action=='timed-voice':return self.json(201,social.timed_voice(data))
                if action=='write':
                    if data.get('local_only_confirm') is not True:raise ValueError('Confirm Ollama cloud features are disabled.')
                    from writing import local_copy
                    with social.lock: profile=dict(social.brands[data.get('brand')])
                    return self.json(200,local_copy(profile,data.get('topic',''),data.get('model','')))
                if action=='profile':return self.json(201,{'brand':social.add_profile(data)})
                if action=='profile-update':social.update_profile(data.get('id'),data);return self.json(200,{'ok':True})
                if action=='draft':return self.json(201,{'post':social.save_draft(data)})
                if action=='starter-campaign':return self.json(201,{'posts':social.starter_campaign(data.get('brand'))})
                if action=='tiktok-inbox':return self.json(200,{'receipt':social.send_tiktok(data)})
                if action=='bulk-creatives':return self.json(201,social.bulk_creatives(data))
                if action=='video-effect':return self.json(201,{'asset':social.effect_video(data)})
                if action=='branded-video':return self.json(201,{'asset':social.branded_video(data)})
                if action=='template-video':return self.json(201,{'asset':social.template_video(data)})
                if action=='trim-video':return self.json(201,{'asset':social.trim_video(data)})
                if action=='media-review':
                    ticket,items,skipped=social.media_review(data.get('group'),data.get('asset'))
                    return self.json(200,{'ticket':ticket,'items':items,'skipped':skipped})
                if action=='media-attach':return self.json(200,{'count':social.media_attach(data.get('group'),data.get('asset'),data.get('ticket'),data.get('confirm'))})
                if action=='narration':return self.json(201,social.narration(data))
                if action=='captions-srt':
                    from captions import srt
                    return self.json(200,{'srt':srt(data.get('cues'))})
                if action=='burn-captions':return self.json(201,{'asset':social.burn_captions(data)})
                if action=='bulk-review':
                    ticket,items,_=social.bulk_review(data.get('group'))
                    return self.json(200,{'ticket':ticket,'items':items})
                if action=='bulk-schedule':return self.json(200,{'count':social.bulk_schedule(data.get('group'),data.get('ticket'),data.get('confirm'))})
                if action=='montage':return self.json(201,{'asset':social.montage(data)})
                if action=='reformat':return self.json(201,{'asset':social.reformat(data.get('asset'),data.get('aspect'))})
                if action=='brief':return self.json(201,{'posts':social.brief(data)})
                if action=='weekly':return self.json(201,{'posts':social.weekly(data.get('start'),data.get('brand'))})
                if action=='schedule':social.schedule(data.get('id'),data.get('confirm'))
                elif action=='cancel':social.cancel(data.get('id'))
                elif action=='duplicate':return self.json(201,{'post':social.duplicate(data.get('id'))})
                elif action=='mark':social.mark_manual(data.get('id'),data.get('platform'))
                elif action=='delete':social.delete_draft(data.get('id'))
                elif action=='discord':social.connect_discord(data.get('brand'),data.get('webhook'))
                elif action=='bluesky':social.connect_bluesky(data.get('brand'),data.get('handle'),data.get('password'))
                elif action in ('mastodon','threads','facebook','instagram','tiktok','linkedin','slack'):social.connect_text_social(data.get('brand'),action,data)
                elif action=='telegram':social.connect_telegram(data.get('brand'),data.get('token'),data.get('channel'))
                elif action=='disconnect':social.disconnect(data.get('brand'),data.get('platform'))
                else:return self.json(404,{'error':'Unknown social action.'})
                return self.json(200,{'ok':True})
            if self.path=='/api/jobs': return self.json(201,{'job':s.submit(data)})
            if self.path=='/api/images':return self.json(201,{'job':s.submit_image(data)})
            if self.path=='/api/images/batch':return self.json(201,{'jobs':s.submit_image_batch(data)})
            if self.path=='/api/cancel': s.cancel(data.get('id'));return self.json(200,{'ok':True})
            return self.json(404,{'error':'Not found.'})
        except (ValueError,TypeError,KeyError,AttributeError) as e: return self.json(400,{'error':str(e)})
        except Exception as e: return self.json(500,{'error':str(e)[:1000]})

def serve(root,comfy,engine_enabled=True,open_browser=True):
    server=ThreadingHTTPServer((HOST,0),Handler)
    try: s=Studio(root,comfy,engine_enabled)
    except Exception: server.server_close();raise
    server.studio=s
    from social import SocialManager
    manager=SocialManager(s);server.social=manager
    from storyboards import Storyboards
    server.storyboards=Storyboards(manager)
    from marketing import Marketing
    server.marketing=Marketing(s.data)
    from command18 import CommandCenter
    server.command_center=CommandCenter(manager,server.marketing)
    from automation19 import Automation
    server.automation=Automation(manager,server.marketing)
    from control20 import ControlCenter
    server.controller=ControlCenter(manager,server.marketing,server.automation)
    from strategy21 import StrategyStudio
    server.strategy=StrategyStudio(manager,server.marketing,server.command_center,server.automation,server.controller)
    from growth22 import GrowthStudio
    from model_manager22 import ModelManager
    server.growth=GrowthStudio(manager,server.marketing,server.command_center,server.automation,server.controller,server.strategy);server.model_manager=ModelManager(s.root)
    from intelligence23 import Intelligence
    server.intelligence=Intelligence(manager,server.marketing,server.controller,server.strategy)
    threading.Thread(target=server.marketing.monitor_loop,daemon=True).start()
    url=f'http://{HOST}:{server.server_port}';print('UGN Marketing —',url,flush=True);print('Keep this window open. Ctrl+C stops the app.',flush=True)
    if open_browser: webbrowser.open(url)
    try: server.serve_forever()
    finally: server.intelligence.stop.set();server.controller.stop.set();server.automation.stop.set();server.command_center.stop.set();server.storyboards.stop.set();server.marketing.watch_stop.set();manager.stop=True;manager.wake.set();s.stop=True;s.wake.set();server.server_close()
