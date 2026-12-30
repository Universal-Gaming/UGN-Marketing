"""Local heuristic highlight selection and styled timed subtitle rendering."""
import math,re,subprocess,textwrap
from pathlib import Path
from dependencies import ffmpeg_path
from timeline import probe
from captions import srt
from promo_auto import stamp

def analyze(src,count,length):
    ff=ffmpeg_path();duration,audio=probe(ff,src)
    if not 5<=duration<=900:raise ValueError('Choose a video between 5 seconds and 15 minutes.')
    if type(count)!=int or not 1<=count<=3 or type(length)!=int or not 5<=length<=30:raise ValueError('Choose 1–3 highlights of 5–30 seconds.')
    length=min(length,duration)
    try:
        # Sample at 5 FPS; timestamp logs are bounded by the 15-minute input limit.
        cmd=[ff,'-hide_banner','-nostdin','-i',str(src),'-vf',"scale=320:-2,fps=5,select='gt(scene,0.25)',showinfo",'-an','-f','null','-']
        r=subprocess.run(cmd,capture_output=True,check=True,timeout=300)
        cuts=[float(v) for v in re.findall(r'pts_time:([0-9.]+)',r.stderr.decode(errors='replace'))]
        silence=[]
        if audio:
            r=subprocess.run([ff,'-hide_banner','-nostdin','-i',str(src),'-vn','-af','silencedetect=n=-35dB:d=0.5','-f','null','-'],capture_output=True,check=True,timeout=300)
            pending=None
            for key,v in re.findall(r'silence_(start|end):\s*(-?[\d.]+)',r.stderr.decode(errors='replace')):
                t=max(0,min(duration,float(v)))
                if key=='start':pending=t
                elif pending is not None:silence.append((pending,t));pending=None
            if pending is not None:silence.append((pending,duration))
    except (OSError,subprocess.SubprocessError):raise ValueError('Could not analyze the video with local FFmpeg.') from None
    positions={0.0,max(0,duration-length)}
    positions.update(float(x) for x in range(0,math.ceil(duration-length),max(1,length//3)))
    positions.update(max(0,min(duration-length,x-length*.25)) for x in cuts)
    candidates=[]
    for a in positions:
        b=a+length;n=sum(a<=c<b for c in cuts)
        active=max(0,1-sum(max(0,min(b,e)-max(a,s)) for s,e in silence)/length) if audio else None
        score=n+(.5*active if active is not None else 0)
        candidates.append({'start':round(a,3),'end':round(b,3),'scene_changes':n,'audio_activity':round(active,2) if active is not None else None,'score':round(score,3)})
    ranked=sorted(candidates,key=lambda c:(-c['score'],c['start']));chosen=[]
    for c in ranked:
        if all(c['end']<=v['start']+.001 or c['start']>=v['end']-.001 for v in chosen):chosen.append(c)
        if len(chosen)==count:break
    return {'duration':duration,'highlights':chosen,'method':'Scene-change density and nonsilent-audio fraction; not semantic importance. Quiet/static videos use earliest available windows.'}

def render_highlights(src,folder,count,length):
    result=analyze(src,count,length);ff=ffmpeg_path();outputs=[]
    for i,c in enumerate(result['highlights'],1):
        out=Path(folder)/f'highlight-{i}.mp4'
        try:subprocess.run([ff,'-hide_banner','-loglevel','error','-nostdin','-y','-ss',str(c['start']),'-i',str(src),'-t',str(c['end']-c['start']),'-map','0:v:0','-map','0:a:0?','-vf','scale=trunc(iw/2)*2:trunc(ih/2)*2','-c:v','libx264','-threads','2','-preset','fast','-crf','23','-pix_fmt','yuv420p','-c:a','aac','-movflags','+faststart',str(out)],check=True,timeout=300)
        except (OSError,subprocess.SubprocessError):raise ValueError('Highlight rendering failed.') from None
        if not out.is_file() or not 0<out.stat().st_size<=100*1024**2:raise ValueError('Highlight exceeds 100 MiB or is empty.')
        outputs.append(out)
    return result,outputs

def parse_srt(raw):
    if not isinstance(raw,str) or not 1<=len(raw)<=30000:raise ValueError('Paste a valid SRT with up to 60 cues.')
    cues=[]
    def seconds(v):
        h,m,s,ms=map(int,re.split('[:,]',v))
        if m>=60 or s>=60:raise ValueError('Invalid SRT timing.')
        return h*3600+m*60+s+ms/1000
    raw=raw.lstrip('\ufeff').replace('\r\n','\n').strip()
    for entry in re.split(r'\n\s*\n',raw):
        lines=entry.splitlines()
        if len(lines)<3 or not lines[0].isdigit():raise ValueError('Invalid SRT cue.')
        match=re.fullmatch(r'(\d{2}:\d{2}:\d{2},\d{3})\s+-->\s+(\d{2}:\d{2}:\d{2},\d{3})',lines[1].strip())
        if not match:raise ValueError('Invalid SRT time range.')
        cues.append({'start':seconds(match[1]),'end':seconds(match[2]),'text':' '.join(lines[2:]).strip()})
    srt(cues);return cues

def animate_subtitles(src,cues,style,color,folder,out):
    if style not in ('fade','slide','pop','karaoke') or not isinstance(color,str) or not re.fullmatch(r'#[0-9a-fA-F]{6}',color):raise ValueError('Choose an animation and hex highlight color.')
    srt(cues);ff=ffmpeg_path();duration,_=probe(ff,src)
    if duration>900 or cues[-1]['end']>duration+.05:raise ValueError('Captions must fit the source video (up to 15 minutes).')
    info=subprocess.run([ff,'-hide_banner','-i',str(src)],capture_output=True,timeout=20).stderr.decode(errors='replace')
    size=re.search(r'Stream #.*Video:.*?\b([0-9]{2,5})x([0-9]{2,5})\b',info)
    if not size:raise ValueError('Cannot read video dimensions.')
    sw,sh=map(int,size.groups());w=720;h=max(360,min(2000,round(w*sh/sw)));font=max(25,min(45,round(w*.048)))
    bgr=color[5:7]+color[3:5]+color[1:3]
    ass=f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 0
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Caption,Arial,{font},&H00{bgr},&H00FFFFFF,&H00101010,&H00000000,-1,0,0,0,100,100,0,0,1,3,1,2,65,65,45,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    for c in cues:
        words=c['text'].split();span=round((c['end']-c['start'])*1000);fade=min(180,span//3);line=r'\N'.join(textwrap.wrap(' '.join(words),width=34))
        if style=='fade':tags=rf'{{\fad({fade},{fade})}}'
        elif style=='slide':tags=rf'{{\move({w//2},{h-15},{w//2},{h-45},0,{min(250,span//2)})\fad({fade},{fade})}}'
        elif style=='pop':tags=rf'{{\fscx75\fscy75\t(0,{min(220,span//2)},\fscx100\fscy100)}}'
        else:
            # Equal-duration word highlights, not actual speech-aligned word timings.
            n=len(words);total=max(1,round(span/10));line=' '.join(rf'{{\k{(i+1)*total//n-i*total//n}}}{v}' for i,v in enumerate(words));tags=''
        ass+=f'Dialogue: 0,{stamp(c["start"])},{stamp(c["end"])},Caption,,0,0,0,,{tags}{line}\n'
    folder=Path(folder);(folder/'animated.ass').write_text(ass,encoding='utf-8-sig')
    try:subprocess.run([ff,'-hide_banner','-loglevel','error','-nostdin','-y','-i',str(src.resolve()),'-map','0:v:0','-map','0:a:0?','-vf','subtitles=animated.ass,scale=trunc(iw/2)*2:trunc(ih/2)*2','-c:v','libx264','-threads','2','-preset','fast','-crf','23','-pix_fmt','yuv420p','-c:a','aac','-movflags','+faststart',str(out.resolve())],cwd=folder,check=True,timeout=900)
    except (OSError,subprocess.SubprocessError):raise ValueError('Animated subtitle render failed.') from None
