"""Non-destructive branded bookends; original media audio is retained, cards are silent."""
import re,subprocess
from pathlib import Path
from templates import render_template,validate_template,SIZES
from dependencies import ffmpeg_path

def bookends(src,folder,out,data):
    d=validate_template(data)
    placement=data.get('placement')
    if placement not in ('both','intro','outro'):raise ValueError('Choose intro, outro or both.')
    ff=ffmpeg_path();folder=Path(folder)
    try:
        info=subprocess.run([ff,'-hide_banner','-i',str(src)],capture_output=True,timeout=20).stderr.decode(errors='replace')
        match=re.search(r'Duration: (\d+):(\d+):(\d+(?:\.\d+)?)',info)
        if not match or not re.search(r'Stream #.*Video:',info):raise ValueError('Could not read the selected video.')
        h,m,s=map(float,match.groups());length=h*3600+m*60+s
        if not 0<length<=240:raise ValueError('Choose a source video up to four minutes long.')
        audio=bool(re.search(r'Stream #.*Audio:',info))
        clips=[]
        if placement in ('both','intro'):
            p=folder/'intro.mp4';render_template(d,folder,p,card='intro');clips.append((p,4,False))
        clips.append((src,length,audio))
        if placement in ('both','outro'):
            p=folder/'outro.mp4';render_template(d,folder,p,card='outro');clips.append((p,4,False))
        w,h=SIZES[d['aspect']];args=[ff,'-hide_banner','-loglevel','error','-nostdin','-y','-filter_complex_threads','1'];filters=[]
        for i,(path,dur,has_audio) in enumerate(clips):
            args+=['-threads','2','-i',str(path)]
            filters.append(f'[{i}:v:0]scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1,fps=24,format=yuv420p,setpts=PTS-STARTPTS[v{i}]')
            if audio:
                if has_audio:filters.append(f'[{i}:a:0]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,apad,atrim=duration={dur:.3f},asetpts=PTS-STARTPTS[a{i}]')
                else:filters.append(f'anullsrc=r=48000:cl=stereo,atrim=duration={dur:.3f},asetpts=PTS-STARTPTS[a{i}]')
        filters.append(''.join(f'[v{i}]'+(f'[a{i}]' if audio else '') for i in range(len(clips)))+f'concat=n={len(clips)}:v=1:a={int(audio)}[v]'+('[a]' if audio else ''))
        args+=['-filter_complex',';'.join(filters),'-map','[v]']
        if audio:args+=['-map','[a]','-c:a','aac','-b:a','128k']
        args+=['-t',f'{sum(c[1] for c in clips)+.1:.3f}','-c:v','libx264','-threads','2','-preset','fast','-crf','23','-pix_fmt','yuv420p','-movflags','+faststart',str(Path(out).resolve())]
        subprocess.run(args,check=True,timeout=600)
    except (OSError,subprocess.SubprocessError):raise ValueError('Branded video assembly failed. Check the MP4 and FFmpeg setup.') from None
