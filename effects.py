"""Allowlisted, non-destructive FFmpeg effects with original audio retained."""
import re,subprocess
from dependencies import ffmpeg_path
FILTERS={'warm':'eq=contrast=1.07:saturation=1.22:gamma_r=1.08:gamma_b=0.94','cool':'eq=contrast=1.05:saturation=1.12:gamma_r=0.93:gamma_b=1.09','mono':'hue=s=0','vivid':'eq=contrast=1.12:saturation=1.35','soft':'eq=contrast=0.92:saturation=0.88:brightness=0.025','mirror':'hflip'}
def apply_effect(src,out,style):
    if style not in FILTERS:raise ValueError('Choose an available video effect.')
    ff=ffmpeg_path()
    try:
        info=subprocess.run([ff,'-hide_banner','-i',str(src)],capture_output=True,timeout=20).stderr.decode(errors='replace')
        m=re.search(r'Duration: (\d+):(\d+):(\d+(?:\.\d+)?)',info)
        if not m or not re.search(r'Stream #.*Video:',info):raise ValueError('Unreadable video.')
        h,mn,s=map(float,m.groups());duration=h*3600+mn*60+s
        if not 0<duration<=240:raise ValueError('Choose a video up to four minutes long.')
        subprocess.run([ff,'-hide_banner','-loglevel','error','-nostdin','-y','-threads','2','-i',str(src),'-map','0:v:0','-map','0:a:0?','-vf',FILTERS[style]+",scale='min(1920,iw)':'min(1920,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2,setsar=1",'-c:v','libx264','-threads','2','-preset','fast','-crf','23','-pix_fmt','yuv420p','-c:a','aac','-b:a','128k','-t',str(duration+.1),'-movflags','+faststart',str(out)],check=True,timeout=600)
    except (OSError,subprocess.SubprocessError):raise ValueError('Video effect failed. Check FFmpeg and source media.') from None
