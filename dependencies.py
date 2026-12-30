"""Opt-in installation of a pinned Windows FFmpeg wheel, no administrator or pip needed."""
import hashlib,json,os,re,shutil,subprocess,sys,tempfile,threading,urllib.parse,urllib.request,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parent
VERSION='0.8.2'
WHEEL='imageio_ffmpeg-0.8.2-py3-none-win_amd64.whl'
DIGEST='c5d528e1daa9c17c71d7a600c31e1a0983ca739a20dd014159b2b7431b0b1ea7'
LIMIT=45*1024*1024
LOCK=threading.Lock()
STATE={'status':'idle','message':'Install local media tools if FFmpeg is missing.'}
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
OPENER=urllib.request.build_opener(NoRedirect())

def portable_ffmpeg(root=ROOT):return root/'media-tools'/'ffmpeg.exe'
def ffmpeg_path(root=ROOT):
    local=portable_ffmpeg(root)
    if local.is_file():return str(local)
    ff=shutil.which('ffmpeg')
    if not ff:
        try:import imageio_ffmpeg;ff=imageio_ffmpeg.get_ffmpeg_exe()
        except (ImportError,RuntimeError):raise ValueError('FFmpeg unavailable. Open System → Install media tools.') from None
    return ff

def status():
    try:ffmpeg_path();ready=True
    except ValueError:ready=False
    return {**STATE,'available':ready,'portable':portable_ffmpeg().is_file(),'supported':os.name=='nt' and sys.maxsize>2**32}

def download_wheel(path):
    with OPENER.open('https://pypi.org/pypi/imageio-ffmpeg/'+VERSION+'/json',timeout=30) as r:
        data=json.loads(r.read(2*1024*1024))
    rows=[x for x in data['urls'] if x['filename']==WHEEL and x['digests']['sha256']==DIGEST]
    if len(rows)!=1:raise ValueError('Pinned media download is unavailable or checksum changed.')
    url=rows[0]['url'];p=urllib.parse.urlsplit(url)
    if p.scheme!='https' or p.netloc!='files.pythonhosted.org' or not p.path.endswith('/'+WHEEL) or p.query or p.fragment:raise ValueError('Unexpected package download location.')
    with OPENER.open(url,timeout=60) as r,path.open('wb') as f:
        size=0;h=hashlib.sha256()
        while True:
            b=r.read(1024*1024)
            if not b:break
            size+=len(b)
            if size>LIMIT:raise ValueError('Media package exceeds expected size.')
            h.update(b);f.write(b)
        if h.hexdigest()!=DIGEST:raise ValueError('Media package checksum mismatch.')

def extract_verified(wheel,folder):
    if hashlib.sha256(wheel.read_bytes()).hexdigest()!=DIGEST:raise ValueError('Media package checksum mismatch.')
    with zipfile.ZipFile(wheel) as z:
        members=[i for i in z.infolist() if re.fullmatch(r'imageio_ffmpeg/binaries/ffmpeg-[A-Za-z0-9_.-]+\.exe',i.filename)]
        if len(members)!=1 or not 0<members[0].file_size<150*1024*1024:raise ValueError('Unexpected media package layout.')
        out=folder/'ffmpeg.exe'
        with z.open(members[0]) as src,out.open('wb') as dest:shutil.copyfileobj(src,dest)
        # Preserve wheel notices without extracting arbitrary paths.
        for i in z.infolist():
            if i.file_size<1024*1024 and re.search(r'(?:^|/)(LICENSE[^/]*|COPYING[^/]*|NOTICE[^/]*)$',i.filename,re.I):
                (folder/('notice-'+str(len(list(folder.glob('notice-*'))))+'.txt')).write_bytes(z.read(i))
    subprocess.run([str(out),'-version'],check=True,capture_output=True,timeout=30)
    subprocess.run([str(out),'-hide_banner','-loglevel','error','-nostdin','-f','lavfi','-i','color=c=black:s=64x64:r=8','-t','0.25','-c:v','libx264','-threads','1','-f','null','-'],check=True,capture_output=True,timeout=30)
    return out

def install(root=ROOT):
    if os.name!='nt' or sys.maxsize<=2**32:raise ValueError('Automatic media setup supports Windows x64 only.')
    target=portable_ffmpeg(root)
    if target.is_file():return
    target.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as d:
        folder=Path(d);wheel=folder/WHEEL
        download_wheel(wheel);out=extract_verified(wheel,folder)
        for notice in folder.glob('notice-*'):notice.replace(target.parent/notice.name)
        out.replace(target)

def start(confirm):
    if confirm is not True:raise ValueError('Approve the media tool download first.')
    if os.name!='nt' or sys.maxsize<=2**32:raise ValueError('Automatic media setup supports Windows x64 only.')
    if not LOCK.acquire(blocking=False):raise ValueError('Media installation is already running.')
    STATE.update(status='installing',message='Downloading and verifying the pinned FFmpeg package (about 39 MB)…')
    def work():
        try:install();STATE.update(status='complete',message='Portable FFmpeg ready. No restart required.')
        except Exception:STATE.update(status='failed',message='Media installation failed. Check your internet, disk space and antivirus, then retry.')
        finally:LOCK.release()
    threading.Thread(target=work,daemon=True).start()
    return status()

if __name__=='__main__':
    try:install();print('Portable FFmpeg ready.')
    except Exception as e:print('Setup failed:',e);sys.exit(1)
