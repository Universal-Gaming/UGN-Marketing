"""Ordered multi-clip edits, trim, speed, fades, effects, preserved or muted source audio."""
import math,re,subprocess
from pathlib import Path
from dependencies import ffmpeg_path
from templates import SIZES
from effects import FILTERS

def timeline_values(data):
    title=data.get('title');aspect=data.get('aspect');clips=data.get('clips')
    if not isinstance(title,str) or not 1<=len(title.strip())<=100 or aspect not in SIZES or not isinstance(clips,list) or not 1<=len(clips)<=8:raise ValueError('Name the timeline and choose 1–8 clips and an orientation.')
    result=[];total=0
    for c in clips:
        if not isinstance(c,dict):raise ValueError('Invalid clip.')
        asset=c.get('asset');start=c.get('start');end=c.get('end');speed=c.get('speed',1);fade=c.get('fade',0);effect=c.get('effect','none');mute=c.get('mute',False)
        if not isinstance(asset,str) or not re.fullmatch(r'[gu]:[0-9a-f]{32}',asset) or type(mute)!=bool:raise ValueError('Choose a saved clip and audio setting.')
        if any(type(x) not in (int,float) or not math.isfinite(x) for x in (start,end,speed,fade)) or speed not in (.5,1,1.5,2) or not 0<=start<end<=14400 or not .5<=end-start<=60:raise ValueError('Each clip must be 0.5–60 seconds with a supported speed.')
        duration=(end-start)/speed
        if duration<.25 or not 0<=fade<=min(2,duration/2) or not isinstance(effect,str) or effect not in ('none',*FILTERS):raise ValueError('Choose a valid fade (up to 2 seconds) and visual effect.')
        total+=duration;result.append(dict(asset=asset,start=start,end=end,speed=speed,fade=fade,effect=effect,mute=mute))
    if total>240:raise ValueError('Timeline cannot exceed four minutes.')
    return {'title':title.strip(),'aspect':aspect,'clips':result,'duration':round(total,3)}

def probe(ff,path):
    try:info=subprocess.run([ff,'-hide_banner','-i',str(path)],capture_output=True,timeout=20).stderr.decode(errors='replace')
    except (OSError,subprocess.SubprocessError):raise ValueError('Cannot read source media.') from None
    match=re.search(r'Duration: (\d+):(\d+):(\d+(?:\.\d+)?)',info)
    if not match or not re.search(r'Stream #.*Video:',info):raise ValueError('Cannot determine source video duration.')
    h,m,s=map(float,match.groups())
    return h*3600+m*60+s,bool(re.search(r'Stream #.*Audio:',info))

def render_timeline(values,sources,out):
    ff=ffmpeg_path();w,h=SIZES[values['aspect']]
    args=[ff,'-hide_banner','-loglevel','error','-nostdin','-y','-filter_complex_threads','1'];filters=[]
    for i,(c,src) in enumerate(zip(values['clips'],sources)):
        length,audio=probe(ff,src);start,end,speed=c['start'],c['end'],c['speed'];span=end-start;dur=span/speed
        if end>length+.025:raise ValueError('Clip end exceeds source duration.')
        args+=['-ss',str(start),'-threads','2','-i',str(src)]
        v=f'[{i}:v:0]trim=duration={span:.6f},setpts=(PTS-STARTPTS)/{speed},scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1,fps=24,format=yuv420p'
        if c['effect']!='none':v+=','+FILTERS[c['effect']]
        v+=f',tpad=stop_mode=clone:stop_duration=0.15,trim=duration={dur:.6f}'
        if c['fade']:v+=f",fade=t=in:st=0:d={c['fade']:.6f},fade=t=out:st={dur-c['fade']:.6f}:d={c['fade']:.6f}"
        filters.append(v+f'[v{i}]')
        if audio and not c['mute']:
            a=f'[{i}:a:0]atrim=duration={span:.6f},asetpts=PTS-STARTPTS,atempo={speed},aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,apad,atrim=duration={dur:.6f}'
            if c['fade']:a+=f",afade=t=in:st=0:d={c['fade']:.6f},afade=t=out:st={dur-c['fade']:.6f}:d={c['fade']:.6f}"
        else:a=f'anullsrc=r=48000:cl=stereo,atrim=duration={dur:.6f}'
        filters.append(a+f'[a{i}]')
    filters.append(''.join(f'[v{i}][a{i}]' for i in range(len(sources)))+f'concat=n={len(sources)}:v=1:a=1[v][a]')
    args+=['-filter_complex',';'.join(filters),'-map','[v]','-map','[a]','-c:v','libx264','-threads','2','-preset','fast','-crf','23','-pix_fmt','yuv420p','-c:a','aac','-b:a','128k','-t',str(values['duration']+.1),'-movflags','+faststart',str(out)]
    try:subprocess.run(args,check=True,timeout=900)
    except (OSError,subprocess.SubprocessError):raise ValueError('Timeline render failed. Check clip lengths, FFmpeg and media.') from None
