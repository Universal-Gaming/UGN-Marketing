"""Non-destructive local video trim and edge fades."""
import math,re,subprocess
from narration import ffmpeg_path

def trim_settings(data):
    start,end,fade=(data.get(k) for k in ('start','end','fade'))
    if any(type(x) not in (int,float) or not math.isfinite(x) for x in (start,end,fade)):
        raise ValueError('Enter numeric start, end and fade times.')
    if not 0<=start<end<=14400 or not .25<=end-start<=240 or not 0<=fade<=min(2,(end-start)/2):
        raise ValueError('Choose a 0.25–240 second clip and optional fades up to 2 seconds each.')
    return start,end,fade

def trim(src,dest,data):
    start,end,fade=trim_settings(data)
    ff=ffmpeg_path()
    try:
        info=subprocess.run([ff,'-hide_banner','-i',str(src)],capture_output=True,timeout=20).stderr.decode(errors='replace')
        match=re.search(r'Duration: (\d+):(\d+):(\d+(?:\.\d+)?)',info)
        if not match:raise ValueError('Cannot determine video duration.')
        h,m,s=map(float,match.groups())
        if end>h*3600+m*60+s+.01:raise ValueError('End time exceeds the source duration.')
        length=end-start
        args=[ff,'-hide_banner','-loglevel','error','-nostdin','-y','-ss',str(start),'-i',str(src),'-t',str(length),'-map','0:v:0','-map','0:a:0?']
        vf='scale=trunc(iw/2)*2:trunc(ih/2)*2,setsar=1'
        if fade:
            vf+=f',fade=t=in:st=0:d={fade:.6f},fade=t=out:st={length-fade:.6f}:d={fade:.6f}'
            if re.search(r'Stream #.*Audio:',info):args+=['-af',f'afade=t=in:st=0:d={fade:.6f},afade=t=out:st={length-fade:.6f}:d={fade:.6f}']
        args+=['-vf',vf,'-c:v','libx264','-threads','2','-preset','fast','-crf','23','-pix_fmt','yuv420p','-c:a','aac','-b:a','128k','-movflags','+faststart',str(dest)]
        subprocess.run(args,check=True,timeout=600)
    except (OSError,subprocess.SubprocessError):raise ValueError('Local video trimming failed. Check the MP4 and FFmpeg installation.') from None
