"""Offline, multi-scene promotional video and multi-format export."""
import math,re,subprocess,textwrap
from pathlib import Path
from templates import PRESETS,SIZES
from dependencies import ffmpeg_path
from captions import srt
from production import timed_voice
from narration import mux
from timeline import probe

def stamp(seconds):
    n=round(seconds*100);return f'{n//360000}:{n//6000%60:02}:{n//100%60:02}.{n%100:02}'

def render(script,data,folder):
    folder=Path(folder);preset=data.get('preset');aspect=data.get('aspect');animation=data.get('animation');transition=data.get('transition');mode=data.get('mode')
    if preset not in PRESETS or aspect not in SIZES or animation not in ('slide','fade') or transition not in ('dip','cut') or mode not in ('silent','voice'):raise ValueError('Choose valid production settings.')
    w,h=SIZES[aspect];bg,accent,secondary=PRESETS[preset];lines=[s['narration'] for s in script['scenes']]
    wav=None
    if mode=='voice':wav,subs,cues,total=timed_voice(lines,data.get('voice',''),data.get('rate',0),folder)
    else:
        cues=[];total=0
        for line in lines:
            end=total+max(3,min(15,len(line.split())*.48));cues.append({'start':round(total,3),'end':round(end,3),'text':line});total=end
        subs=folder/'narration.srt';subs.write_text(srt(cues),encoding='utf-8')
    ass=f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 1
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Title,Arial,{int(w*.063)},&H00FFFFFF,&H00FFFFFF,&H00201420,&H00000000,-1,0,0,0,100,100,0,0,1,2,1,5,55,55,0,1
Style: Body,Arial,{int(w*.046)},&H00FFFFFF,&H00FFFFFF,&H00201420,&H00000000,0,0,0,0,100,100,0,0,1,2,1,5,55,55,0,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    def wrap(value,width):return r'\N'.join(textwrap.wrap(re.sub(r'[{}\\\x00-\x1f\x7f]',' ',value),width=width))
    ff=ffmpeg_path();args=[ff,'-hide_banner','-loglevel','error','-nostdin','-y'];filters=[]
    for i,c in enumerate(cues):
        # Keep scene frames aligned with the cumulative cue clock.
        duration=(math.ceil(c['end']*24)-math.ceil(c['start']*24))/24
        args+=['-f','lavfi','-i',f'color=c={bg}:s={w}x{h}:r=24:d={duration:.6f}']
        fade=min(.22,duration/4)
        effects=f'drawbox=x={w//13}:y={h//10}:w={w*11//13}:h=7:color={accent}:t=fill,drawbox=x={w//13}:y={h*9//10}:w={w*11//13}:h=7:color={secondary}:t=fill'
        if transition=='dip':effects+=f',fade=t=in:st=0:d={fade:.4f},fade=t=out:st={duration-fade:.4f}:d={fade:.4f}'
        filters.append(f'[{i}:v]{effects},setsar=1,format=yuv420p[v{i}]')
        start,end=stamp(c['start']),stamp(c['end'])
        title=wrap(script['title'],max(16,w//34));body=wrap(c['text'],max(21,w//25))
        ms=round(fade*1000) if transition=='dip' else 0
        pos=rf'\move({w//2},{h//4+40},{w//2},{h//4},0,400)' if animation=='slide' else rf'\pos({w//2},{h//4})'
        if animation=='fade':ms=max(ms,150)
        ass+=f'Dialogue: 0,{start},{end},Title,,0,0,0,,{{{pos}\\fad({ms},{ms})}}{title}\n'
        ass+=f'Dialogue: 0,{start},{end},Body,,0,0,0,,{{\\pos({w//2},{h*62//100})\\fad({ms},{ms})}}{body}\n'
    (folder/'auto.ass').write_text(ass,encoding='utf-8-sig')
    filters.append(''.join(f'[v{i}]' for i in range(len(cues)))+f'concat=n={len(cues)}:v=1:a=0[base]')
    filters.append('[base]subtitles=auto.ass[out]')
    out=folder/'auto.mp4'
    try:
        subprocess.run(args+['-filter_complex_threads','1','-filter_complex',';'.join(filters),'-map','[out]','-an','-c:v','libx264','-threads','2','-preset','fast','-crf','23','-pix_fmt','yuv420p','-movflags','+faststart',str(out.resolve())],cwd=folder,check=True,timeout=600)
        if wav:
            voiced=folder/'voiced.mp4';mux(out,wav,voiced,total);out=voiced
    except (OSError,subprocess.SubprocessError):raise ValueError('Automatic local video rendering failed. Check FFmpeg and installed speech voices.') from None
    return out,wav,subs,cues,total

def resize_batch(src,folder):
    ff=ffmpeg_path();duration,_=probe(ff,src)
    if not 0<duration<=240:raise ValueError('Choose a video no longer than four minutes.')
    result={}
    for aspect,(w,h) in SIZES.items():
        out=Path(folder)/(aspect+'.mp4')
        vf=f'scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1,fps=24'
        try:subprocess.run([ff,'-hide_banner','-loglevel','error','-nostdin','-y','-i',str(src),'-map','0:v:0','-map','0:a:0?','-vf',vf,'-c:v','libx264','-threads','2','-preset','fast','-crf','23','-pix_fmt','yuv420p','-c:a','aac','-b:a','128k','-movflags','+faststart',str(out)],check=True,timeout=600)
        except (OSError,subprocess.SubprocessError):raise ValueError('Automatic resizing failed. Check FFmpeg and the source video.') from None
        if not out.is_file() or not 0<out.stat().st_size<=100*1024**2:raise ValueError('A resized video exceeds 100 MiB or is empty.')
        result[aspect]=out
    return result
