"""Offline installation backup/restore. Only allowlisted local data; no credentials."""
from __future__ import annotations
import argparse,hashlib,json,re,shutil,sys,tempfile,time,zipfile
from pathlib import Path
from instance import instance_lock
ROOT=Path(__file__).resolve().parent
JSONS={'profiles.json','social.json','marketing.json','jobs.json','storyboards.json'}
MAX_TOTAL=10*1024**3
MAX_JSON=96*1024**2
MEDIA=re.compile(r'(?:social-assets/[0-9a-f]{32}\.mp4|videos/[0-9a-f]{32}\.(?:mp4|png)|narrations/[0-9a-f]{32}\.(?:wav|srt)|marketing-library/[0-9a-f]{32}\.png|exports/(?:creative-[0-9a-f]{32}\.zip|thumbnail-[0-9a-f]{32}\.png|[0-9a-f]{32}-[a-z]+\.zip))')
ID=re.compile(r'[0-9a-f]{32}')
def allowed(name,media):
    return name in JSONS or media and MEDIA.fullmatch(name) is not None
def digest_stream(src,dest=None,limit=MAX_TOTAL):
    h=hashlib.sha256();size=0
    while True:
        chunk=src.read(1024*1024)
        if not chunk:break
        size+=len(chunk)
        if size>limit:raise ValueError('Backup entry exceeds allowed size.')
        h.update(chunk)
        if dest:dest.write(chunk)
    return size,h.hexdigest()
def read_json(path):
    if path.stat().st_size>MAX_JSON:raise ValueError('Metadata file too large.')
    return json.loads(path.read_text(encoding='utf-8'))
def write_json(path,data):
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
def scrub(value):
    # Remove connection fingerprints and known credential fields in persisted metadata.
    if isinstance(value,dict):return {k:scrub(v) for k,v in value.items() if k.lower() not in ('account','token','access_token','refresh_token','client_secret','password','webhook','api_key','authorization')}
    if isinstance(value,list):return [scrub(v) for v in value]
    return value
def sanitize(folder):
    """Make restored work inert before app launch. Preserve histories and manual drafts."""
    from profiles import profile_values
    from social import validate,PLATFORMS
    profiles=read_json(folder/'profiles.json') if (folder/'profiles.json').exists() else {}
    if not isinstance(profiles,dict) or any(not ID.fullmatch(k) for k in profiles):raise ValueError('Invalid backup profile IDs.')
    profiles={k:profile_values(v) for k,v in profiles.items()}
    if (folder/'profiles.json').exists():write_json(folder/'profiles.json',profiles)
    p=folder/'social.json'
    if p.exists():
        s=scrub(read_json(p))
        if not isinstance(s,dict) or not isinstance(s.get('posts'),list) or not isinstance(s.get('assets'),list) or not isinstance(s.get('production',{}),dict):raise ValueError('Invalid social metadata.')
        seen=set()
        for post in s['posts']:
            if not isinstance(post,dict) or not isinstance(post.get('id'),str) or not ID.fullmatch(post['id']) or post['id'] in seen:raise ValueError('Invalid or duplicate post ID.')
            seen.add(post['id']);targets=post.get('targets',[])
            if not isinstance(targets,list) or not targets or any(not isinstance(t,dict) or t.get('platform') not in PLATFORMS for t in targets):raise ValueError('Invalid restored destinations.')
            validated=validate(dict(post,render=False,targets=[{'platform':t['platform'],'mode':'manual'} for t in targets]),profiles)
            # Preserve historical receipt/status; never restart a scheduled/in-flight upload.
            post.update({k:v for k,v in validated.items() if k!='targets'})
            for t in targets:
                t['mode']='manual';t.pop('account',None)
                if t.get('status') not in ('draft','published','published_manual','cancelled','failed','needs_review'):
                    t.update(status='needs_review',detail='Restored backup; verify original destination before any retry.')
            post.pop('approved',None);post['render']=False
            if post.get('render_stage')=='submitting':post['render_stage']='failed'
        for a in s['assets']:
            if not isinstance(a,dict) or not isinstance(a.get('id'),str) or not ID.fullmatch(a['id']):raise ValueError('Invalid asset ID.')
        production=s.get('production',{})
        for row in production.get('production_queue',[]):
            if row.get('status') not in ('complete','failed','cancelled','interrupted'):row.update(status='interrupted',detail='Restored backup; review before requeuing.')
        for w in production.get('automation19',{}).get('workflows',[]):w.update(frequency='manual',last_period=None)
        for a in production.get('control20',{}).get('agents',[]):a.update(frequency='manual',last_period=None)
        for setting in production.get('intelligence23',{}).get('report_settings',{}).values():setting['enabled']=False
        for key in ('automation19','control20','strategy21'):
            for r in production.get(key,{}).get('runs',[]):
                if r.get('status')=='running':r.update(status='interrupted',detail='Restored backup; no automatic retry.')
        for r in production.get('control20',{}).get('reviews',[]):
            if r.get('status')=='pending':r.update(status='stale')
        for a in production.get('automation19',{}).get('assets',[]):
            if not isinstance(a.get('id'),str) or not ID.fullmatch(a['id']):raise ValueError('Invalid library ID.')
        write_json(p,s)
    for filename in ('jobs.json','storyboards.json'):
        p=folder/filename
        if not p.exists():continue
        rows=scrub(read_json(p))
        if not isinstance(rows,list):raise ValueError('Invalid render metadata.')
        for r in rows:
            if not isinstance(r,dict) or not isinstance(r.get('id'),str) or not ID.fullmatch(r['id']):raise ValueError('Invalid render ID.')
            if r.get('status') not in ('complete','failed','cancelled'):r.update(status='failed',detail='Restored backup; no automatic render.',stage='Restored backup; no automatic render.')
        write_json(p,rows)
    p=folder/'marketing.json'
    if p.exists():
        m=scrub(read_json(p))
        if not isinstance(m,dict):raise ValueError('Invalid marketing metadata.')
        for w in m.get('watches',[]):w['enabled']=False
        write_json(p,m)

def create_backup(root,destination,media=True):
    root=Path(root).resolve();destination=Path(destination).resolve()
    if destination.exists() or destination.suffix.lower()!='.zip':raise ValueError('Choose a new ZIP filename; existing files will not be overwritten.')
    if destination.is_relative_to(root/'data'):raise ValueError('Save backups outside the data folder.')
    if not destination.parent.is_dir():raise ValueError('Choose an existing destination folder.')
    if not (root/'data').is_dir():raise ValueError('No application data to back up.')
    with instance_lock(root),tempfile.TemporaryDirectory(dir=destination.parent) as stage:
        work=Path(stage);manifest=[];total=0;temp=work/'backup.zip'
        with zipfile.ZipFile(temp,'w',zipfile.ZIP_DEFLATED,compresslevel=3,allowZip64=True) as z:
            paths=[root/'data'/n for n in JSONS]
            if media:
                for f in ('videos','social-assets','narrations','marketing-library','exports'):
                    folder=root/'data'/f
                    if folder.is_dir() and not folder.is_symlink():paths.extend(folder.iterdir())
            for path in sorted(paths):
                name=path.relative_to(root/'data').as_posix()
                if not allowed(name,media) or not path.is_file() or path.is_symlink():continue
                if name in JSONS:
                    raw=json.dumps(scrub(read_json(path)),ensure_ascii=False).encode()
                    size=len(raw);sha=hashlib.sha256(raw).hexdigest();z.writestr(name,raw)
                else:
                    if path.stat().st_size>MAX_TOTAL-total:raise ValueError('Backup exceeds 10 GiB.')
                    with path.open('rb') as src,z.open(name,'w',force_zip64=True) as dst:size,sha=digest_stream(src,dst,MAX_TOTAL-total)
                total+=size
                if total>MAX_TOTAL or len(manifest)>=20000:raise ValueError('Backup exceeds size or file limit.')
                manifest.append({'path':name,'size':size,'sha256':sha})
            if not manifest:raise ValueError('No saved application data.')
            z.writestr('manifest.json',json.dumps({'format':'ugn-installation-backup','version':1,'media':bool(media),'created':time.time(),'entries':manifest}))
        if destination.exists():raise ValueError('Destination already exists.')
        # Exclusive copy avoids replacing a concurrently created archive.
        try:
            with destination.open('xb') as dest,temp.open('rb') as src:shutil.copyfileobj(src,dest)
        except FileExistsError:raise ValueError('Destination already exists.') from None
        except Exception:destination.unlink(missing_ok=True);raise
        return {'entries':len(manifest),'bytes':total,'path':str(destination)}
def validate_archive(source,folder,extract):
    total=0
    with zipfile.ZipFile(source) as z:
        infos=z.infolist()
        if len(infos)>20001 or len({i.filename for i in infos})!=len(infos):raise ValueError('Invalid archive file list.')
        mi=z.getinfo('manifest.json')
        if mi.file_size>8*1024**2:raise ValueError('Oversized backup manifest.')
        m=json.loads(z.read(mi));entries=m.get('entries')
        if m.get('format')!='ugn-installation-backup' or m.get('version')!=1 or type(m.get('media'))!=bool or not isinstance(entries,list) or not 1<=len(entries)<=20000:raise ValueError('Invalid backup manifest.')
        expected={'manifest.json'}
        for e in entries:
            name=e.get('path');size=e.get('size');sha=e.get('sha256')
            if not isinstance(name,str) or name in expected or not allowed(name,m['media']) or type(size)!=int or size<0 or not isinstance(sha,str) or not re.fullmatch(r'[0-9a-f]{64}',sha):raise ValueError('Invalid backup entry.')
            expected.add(name);info=z.getinfo(name);total+=size
            if info.file_size!=size or total>MAX_TOTAL or name in JSONS and size>MAX_JSON or info.is_dir():raise ValueError('Backup entry size mismatch.')
        if set(i.filename for i in infos)!=expected:raise ValueError('Unexpected archive members.')
        if extract and shutil.disk_usage(folder).free<total+32*1024**2:raise ValueError('Not enough free disk space.')
        for e in entries:
            if extract or e['path'] in JSONS:
                path=folder/e['path'];path.parent.mkdir(exist_ok=True)
                with z.open(e['path']) as src,path.open('wb') as dst:size,sha=digest_stream(src,dst,e['size'])
            else:
                with z.open(e['path']) as src:size,sha=digest_stream(src,None,e['size'])
            if size!=e['size'] or sha!=e['sha256']:raise ValueError('Backup checksum mismatch.')
    return {'entries':len(entries),'bytes':total,'media':m['media']}

def verify_backup(source):
    # Stage metadata only; stream media without installing it.
    with tempfile.TemporaryDirectory() as tmp:
        folder=Path(tmp);result=validate_archive(Path(source),folder,False);sanitize(folder);return result

def restore_backup(root,source):
    root=Path(root).resolve();source=Path(source).resolve();data=root/'data'
    if source.is_relative_to(data):raise ValueError('Choose an archive outside the target data folder.')
    # instance_lock creates the lock file, but no other data is permitted.
    with instance_lock(root):
        if any(p.name!='instance.lock' for p in data.iterdir()):raise ValueError('Restore requires a fresh extraction with no existing application data.')
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            folder=Path(tmp);total=0
            result=validate_archive(source,folder,True)
            sanitize(folder)
            moved=[]
            try:
                for p in folder.iterdir():
                    target=data/p.name
                    if target.exists():raise ValueError('Target data changed during restore.')
                    p.replace(target);moved.append(target)
            except Exception:
                for p in moved:p.replace(folder/p.name)
                raise
            return result
def main():
    parser=argparse.ArgumentParser();parser.add_argument('action',choices=('backup','restore','verify'));args=parser.parse_args()
    print('Close UGN Marketing before using this offline tool. Credentials and model/runtime files are excluded.')
    if args.action=='backup':
        path=Path(input('New ZIP path (outside data): ').strip().strip('"')).expanduser()
        media=input('Include completed media and export files? [Y/n]: ').strip().lower() not in ('n','no')
        print(create_backup(ROOT,path,media))
    elif args.action=='verify':
        path=Path(input('Backup ZIP path: ').strip().strip('"')).expanduser()
        print(verify_backup(path));print('Archive checksums and metadata validated; no data restored.')
    else:
        path=Path(input('Backup ZIP path: ').strip().strip('"')).expanduser()
        if input('Restore into this fresh extraction, disabling active work? Type RESTORE: ').strip()!='RESTORE':return
        print(restore_backup(ROOT,path));print('Restore complete. Reconnect accounts and review work before scheduling.')
if __name__=='__main__':
    try:main()
    except Exception as e:print('ERROR:',e,file=sys.stderr);sys.exit(1)
