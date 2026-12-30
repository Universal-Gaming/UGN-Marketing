"""Launch private ComfyUI worker, then the UGN Marketing browser UI."""
import argparse, os, subprocess, sys, time, urllib.request, webbrowser
from pathlib import Path
from models import model_ready
from images import checkpoints
from studio import serve
from instance import instance_lock
ROOT=Path(__file__).resolve().parent
COMFY=ROOT/'engine'/'ComfyUI'

def run():
    p=argparse.ArgumentParser();p.add_argument('--ui-only',action='store_true');p.add_argument('--no-browser',action='store_true');a=p.parse_args()
    proc=None;log=None
    try:
        if not a.ui_only:
            if not model_ready(COMFY,'t2v') and not checkpoints(COMFY): raise RuntimeError('Model files missing. Install the video engine or add a compatible image checkpoint.')
            # Never attach to an arbitrary existing service or expose the backend on the LAN.
            try:
                urllib.request.urlopen('http://127.0.0.1:8189/system_stats',timeout=1).close()
            except OSError: pass
            else: raise RuntimeError('Port 8189 already has a ComfyUI service. Close it and restart UGN Marketing.')
            (ROOT/'data').mkdir(exist_ok=True); log=(ROOT/'data'/'engine.log').open('w',encoding='utf-8')
            args=[sys.executable,str(COMFY/'main.py'),'--listen','127.0.0.1','--port','8189','--lowvram','--cpu-vae','--disable-auto-launch','--disable-all-custom-nodes','--disable-api-nodes','--cache-none']
            env=os.environ.copy();env['HF_HUB_OFFLINE']='1';env['TRANSFORMERS_OFFLINE']='1'
            proc=subprocess.Popen(args,cwd=COMFY,stdout=log,stderr=subprocess.STDOUT,env=env)
            print('Starting local rendering engine. See data/engine.log for details.',flush=True)
            for _ in range(180):
                if proc.poll() is not None: raise RuntimeError('Rendering engine stopped. Read data/engine.log.')
                try:
                    urllib.request.urlopen('http://127.0.0.1:8189/system_stats',timeout=2).close();break
                except OSError: time.sleep(1)
            else: raise RuntimeError('Engine startup timed out. Read data/engine.log.')
        serve(ROOT,COMFY,engine_enabled=not a.ui_only,open_browser=not a.no_browser)
    except KeyboardInterrupt: print('\nClosing UGN Marketing…')
    finally:
        if proc and proc.poll() is None:
            proc.terminate()
            try: proc.wait(15)
            except subprocess.TimeoutExpired: proc.kill();proc.wait()
        if log: log.close()
def main():
    with instance_lock(ROOT):run()

if __name__=='__main__':
    try: main()
    except Exception as e: print('ERROR:',e,file=sys.stderr);sys.exit(1)
