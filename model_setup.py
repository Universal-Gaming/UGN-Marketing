"""Explicit, checksum-verified model downloads to the portable installation.

No account, no remote inference. Local CPU Whisper is a separate optional runtime.
"""
import hashlib,json,os,re,shutil,subprocess,sys,tempfile,threading,urllib.request,zipfile
from pathlib import Path
from models import FILES,BASE
ROOT=Path(__file__).resolve().parent
WHISPER_VERSION='v1.8.6'
WHISPER_ZIP='https://github.com/ggml-org/whisper.cpp/releases/download/'+WHISPER_VERSION+'/whisper-bin-x64.zip'
WHISPER_ZIP_SHA='b07ea0b1b4115a38e1a7b07debf581f0b77d999925f8acb8f39d322b0ba0a822'
WHISPER_MODEL='https://huggingface.co/ggerganov/whisper.cpp/resolve/fb5ed9369c26eaf08392504d8446da431e0fffb9/ggml-base.en.bin'
WHISPER_MODEL_SHA='a03779c86df3323075f5e796cb2ce5029f00ec8869eee3fdfb897afe36c6d002'
SD15_URL='https://huggingface.co/stable-diffusion-v1-5/stable-diffusion-v1-5/resolve/main/v1-5-pruned-emaonly.safetensors'
SD15_SHA='6ce0161689b3853acaa03779ec93eafe75a02f4ced659bee03f50797806fa2fa'
OLLAMA_MODEL='qwen2.5:3b'
VISION_MODEL='qwen2.5vl:3b'
LOCK=threading.Lock()
STATE={'status':'idle','message':'Choose an optional model installation.'}

def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return h.hexdigest()

def download(url,digest,target,limit):
    target=Path(target);target.parent.mkdir(parents=True,exist_ok=True)
    if target.exists():
        if sha(target)!=digest:raise ValueError('Existing model checksum mismatch. Move it aside before retrying.')
        return
    if shutil.disk_usage(target.parent).free<limit+100*1024*1024:raise ValueError('Not enough free disk space for this download.')
    temp=target.with_suffix(target.suffix+'.download')
    try:
        # Fixed HTTPS source allowlist; curl restricts redirect protocols to HTTPS.
        subprocess.run(['curl.exe' if os.name=='nt' else 'curl','--fail','--location','--proto','=https','--proto-redir','=https','--retry','2','--connect-timeout','20','--max-filesize',str(limit),'--output',str(temp),url],check=True,timeout=14400)
        if not temp.is_file() or temp.stat().st_size>limit or sha(temp)!=digest:raise ValueError('Downloaded package failed integrity verification.')
        temp.replace(target)
    except (OSError,subprocess.SubprocessError):raise ValueError('Model download failed. Check the connection and available disk space.') from None
    finally:temp.unlink(missing_ok=True)

def extract_whisper(archive,folder,digest=None):
    digest=digest or WHISPER_ZIP_SHA
    if sha(archive)!=digest:raise ValueError('Whisper runtime checksum mismatch.')
    folder=Path(folder);folder.mkdir(exist_ok=True)
    total=0;seen=set()
    with zipfile.ZipFile(archive) as z:
        for i in z.infolist():
            # Flatten only the upstream executable, runtime DLLs, and notices.
            raw=i.filename.replace('\\','/');parts=raw.split('/')
            if raw.startswith('/') or '..' in parts or ':' in raw or i.is_dir():continue
            name=parts[-1]
            if not (name.lower()=='whisper-cli.exe' or re.fullmatch(r'[A-Za-z0-9_.-]+\.dll',name,re.I) or re.fullmatch(r'(?:LICENSE|NOTICE|COPYING)[A-Za-z0-9_.-]*',name,re.I)):continue
            if name.lower() in seen or i.file_size>50*1024*1024:raise ValueError('Unexpected Whisper runtime layout.')
            seen.add(name.lower());total+=i.file_size
            if total>100*1024*1024:raise ValueError('Whisper runtime archive is too large.')
            with z.open(i) as src,(folder/name).open('wb') as dst:shutil.copyfileobj(src,dst)
    if not (folder/'whisper-cli.exe').is_file():raise ValueError('Whisper executable missing from verified archive.')
    return folder/'whisper-cli.exe'

def whisper_paths(root=ROOT):
    folder=Path(root)/'speech-tools';return folder/'bin'/'whisper-cli.exe',folder/'ggml-base.en.bin'

def whisper_ready(root=ROOT):
    exe,model=whisper_paths(root);return exe.is_file() and model.is_file() and model.stat().st_size>100*1024*1024

def install_whisper(root=ROOT):
    root=Path(root);exe,model=whisper_paths(root);folder=exe.parent.parent;folder.mkdir(exist_ok=True)
    if os.name!='nt' or sys.maxsize<=2**32:raise ValueError('Automatic Whisper setup supports Windows x64.')
    if not exe.exists():
        with tempfile.TemporaryDirectory(dir=folder) as d:
            tmp=Path(d);archive=tmp/'whisper.zip';download(WHISPER_ZIP,WHISPER_ZIP_SHA,archive,20*1024*1024)
            staged=tmp/'bin';path=extract_whisper(archive,staged)
            check=subprocess.run([str(path),'-h'],cwd=staged,capture_output=True,timeout=30)
            if check.returncode not in (0,1) or b'usage' not in (check.stdout+check.stderr).lower():raise ValueError('Whisper CPU runtime could not start.')
            if exe.parent.exists():raise ValueError('Existing incomplete Whisper runtime. Move speech-tools/bin aside.')
            staged.replace(exe.parent)
    download(WHISPER_MODEL,WHISPER_MODEL_SHA,model,160*1024*1024)

def install_image(root=ROOT):
    path=Path(root)/'engine'/'ComfyUI'/'models'/'checkpoints'/'v1-5-pruned-emaonly.safetensors'
    download(SD15_URL,SD15_SHA,path,4400*1024*1024)

def install_wan(root=ROOT,model="t2v"):
    # The engine itself remains a separate install with Python/Git and GPU driver prerequisites.
    for key in ('encoder','vae',model):
        rel,digest=FILES[key]
        download(BASE+rel,digest,Path(root)/'engine'/'ComfyUI'/'models'/rel,12*1024*1024*1024)

def ollama_pull(model=OLLAMA_MODEL):
    if model not in (OLLAMA_MODEL,VISION_MODEL):raise ValueError('Choose a supported local model.')
    # Request the fixed local registry model only, no cloud model, no user data.
    from writing import NoRedirect
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    req=urllib.request.Request('http://127.0.0.1:11434/api/pull',data=json.dumps({'model':model,'stream':False}).encode(),headers={'Content-Type':'application/json'})
    try:
        with opener.open(req,timeout=3600) as r:d=json.loads(r.read(1024*1024))
        if d.get('status')!='success':raise ValueError()
    except Exception:raise ValueError('Local Ollama model pull failed. Install/start Ollama in local-only mode.') from None

def status(root=ROOT):
    root=Path(root)
    return {**STATE,'whisper_ready':whisper_ready(root),'image_present':(root/'engine'/'ComfyUI'/'models'/'checkpoints'/'v1-5-pruned-emaonly.safetensors').is_file(),'wan_present':all((root/'engine'/'ComfyUI'/'models'/FILES[k][0]).is_file() for k in ('encoder','vae','t2v')),'vace_present':all((root/'engine'/'ComfyUI'/'models'/FILES[k][0]).is_file() for k in ('encoder','vae','vace')),'engine_installed':(root/'engine'/'installed.ok').is_file(),'supported':os.name=='nt' and sys.maxsize>2**32}

def start(model,confirm,root=ROOT):
    if confirm is not True:raise ValueError('Approve the download and model license first.')
    if model not in ('whisper','image','wan','vace','ollama','vision'):raise ValueError('Choose an available model.')
    if os.name!='nt' or sys.maxsize<=2**32:raise ValueError('Model setup supports Windows x64.')
    if not LOCK.acquire(blocking=False):raise ValueError('Another model installation is running.')
    STATE.update(status='installing',message='Downloading '+model+' model. Large files may take time.',model=model)
    def work():
        try:
            if model=='whisper':install_whisper(root)
            elif model=='image':install_image(root)
            elif model=='wan':install_wan(root)
            elif model=='vace':install_wan(root,'vace')
            elif model=='vision':ollama_pull(VISION_MODEL)
            else:ollama_pull()
            STATE.update(status='complete',message='Selected model installed. GPU weights require an existing compatible local engine; restart if needed.')
        except Exception:STATE.update(status='failed',message='Model setup failed. Check the connection, disk space, prerequisites and model integrity.')
        finally:LOCK.release()
    threading.Thread(target=work,daemon=True).start()
    return status(root)

if __name__=='__main__':
    if sys.argv[1:]==['--whisper']:install_whisper();print('Whisper CPU ready.')
    else:raise SystemExit('Use --whisper or the in-app installer.')
