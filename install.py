"""Install locally on Windows with Python 3.12 x64 and Git. No admin needed."""
import argparse, hashlib, os, shutil, subprocess, sys
from pathlib import Path
from models import FILES, BASE
ROOT=Path(__file__).resolve().parent
COMFY=ROOT/'engine'/'ComfyUI'
VENV=ROOT/'engine'/'venv'
PY=VENV/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
RELEASE='v0.50.0'

def run(*args):
    print('>', ' '.join(map(str,args)),flush=True)
    subprocess.run([str(a) for a in args],check=True)

def sha256(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(4*1024*1024),b''): h.update(chunk)
    return h.hexdigest()

def download(key):
    rel,digest=FILES[key]; target=COMFY/'models'/rel; target.parent.mkdir(parents=True,exist_ok=True)
    if target.exists():
        print('Verifying existing',target.name,flush=True)
        if sha256(target)==digest: return
        raise RuntimeError(f'Existing {target} has an unexpected checksum. Move it aside, then rerun setup.')
    partial=target.with_suffix(target.suffix+'.part')
    if partial.exists() and sha256(partial)==digest:
        partial.replace(target);return
    print('Downloading',target.name,flush=True)
    run('curl','--fail','--location','--retry','3','--retry-delay','5','--continue-at','-','--output',partial,BASE+rel)
    if sha256(partial)!=digest:
        raise RuntimeError(f'Checksum failed for {partial.name}. Delete only that partial file and retry.')
    partial.replace(target)
    print('Verified',target.name,flush=True)

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--vace',action='store_true');args=ap.parse_args()
    if sys.version_info[:2]!=(3,12): raise RuntimeError('Run with 64-bit Python 3.12 (py -3.12 install.py).')
    if sys.maxsize<2**32: raise RuntimeError('64-bit Python is required.')
    for command in ['git','curl']:
        if not shutil.which(command): raise RuntimeError(f'{command} is not available on PATH. See README.md.')
    print(f'Free disk: {shutil.disk_usage(ROOT).free/1e9:.1f} GB. Allow at least 30 GB on the installation drive.')
    COMFY.parent.mkdir(exist_ok=True)
    scratch=COMFY.parent/'setup-temp';scratch.mkdir(exist_ok=True)
    os.environ['TMP']=os.environ['TEMP']=str(scratch)
    os.environ['PIP_NO_CACHE_DIR']='1'
    if not (COMFY/'main.py').exists(): run('git','clone','--depth','1','--branch',RELEASE,'https://github.com/Comfy-Org/ComfyUI.git',COMFY)
    actual=subprocess.check_output(['git','-C',str(COMFY),'describe','--tags','--exact-match'],text=True).strip()
    if actual!=RELEASE: raise RuntimeError(f'Expected {RELEASE}; found {actual}. Use a clean UGN folder.')
    if not PY.exists(): run(sys.executable,'-m','venv',VENV)
    if not (ROOT/'engine'/'installed.ok').exists():
        run(PY,'-m','pip','install','--upgrade','pip')
        run(PY,'-m','pip','install','torch==2.9.0','torchvision==0.24.0','torchaudio==2.9.0','--index-url','https://download.pytorch.org/whl/cu128')
        run(PY,'-m','pip','install','-r',COMFY/'requirements.txt','imageio-ffmpeg','websocket-client')
        run(PY,'-m','pip','check')
        (ROOT/'engine'/'installed.ok').write_text(RELEASE)
    run(PY,'-c','import torch; print(torch.__version__); assert torch.cuda.is_available(), "CUDA unavailable: update Nvidia drivers and verify GTX/RTX GPU"; print(torch.cuda.get_device_name(0), round(torch.cuda.get_device_properties(0).total_memory/1024**3,1), "GiB VRAM")')
    for key in ['encoder','vae','t2v']+(['vace'] if args.vace else []): download(key)
    print('\nSetup complete. Close this window and open Start UGN Marketing with Video.cmd.')

if __name__=='__main__':
    try: main()
    except Exception as e: print('\nSETUP FAILED:',e,file=sys.stderr);sys.exit(1)
