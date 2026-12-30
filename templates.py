"""Reusable local kinetic-title promos, rendered offline with FFmpeg and libass."""
import re,subprocess,textwrap
from pathlib import Path
from dependencies import ffmpeg_path
PRESETS={
    'launch':('0x11142C','0x9566FF','0x37DAEA'),
    'event':('0x15253B','0xFFAA55','0x6CF1CC'),
    'recruit':('0x142E2B','0x32D6A1','0xE8D87B'),
    'update':('0x102C49','0x5FA9FF','0xD3EFED'),
    'spotlight':('0x32182F','0xF18CAD','0xFAD178'),
    'milestone':('0x242235','0xFFD166','0xF6F4E8')
}
SIZES={'vertical':(720,1280),'square':(720,720),'wide':(1280,720)}

def validate_template(data):
    preset=data.get('preset');aspect=data.get('aspect')
    if preset not in PRESETS or aspect not in SIZES:raise ValueError('Choose a video template and format.')
    out={}
    for key,limit in [('title',80),('highlight',120),('cta',100)]:
        value=data.get(key,'')
        if not isinstance(value,str) or not 1<=len(value.strip())<=limit or re.search(r'[{}\\\x00-\x1f\x7f]',value):raise ValueError('Enter a single-line title, highlight and call to action within the limits; no braces or backslashes.')
        out[key]=value.strip()
    return dict(preset=preset,aspect=aspect,**out)

def render_template(data,folder,out,card=None):
    d=validate_template(data);w,h=SIZES[d['aspect']];bg,accent,secondary=PRESETS[d['preset']]
    # ASS override tags are generated only by the app. Untrusted text excludes escape/control characters.
    cols=max(18,w//30)
    lines=[r'\N'.join(textwrap.wrap(d[k],width=cols,break_long_words=True,break_on_hyphens=False)) for k in ('title','highlight','cta')]
    ass=f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 1
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Hero,Arial,{int(w*.067)},&H00FFFFFF,&H00FFFFFF,&H00201420,&H00000000,-1,0,0,0,100,100,0,0,1,2,1,5,60,60,40,1
Style: Body,Arial,{int(w*.052)},&H00FFFFFF,&H00FFFFFF,&H00201420,&H00000000,0,0,0,0,100,100,0,0,1,2,1,5,60,60,40,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    if card is not None:
        if card not in ('intro','outro'):raise ValueError('Invalid title card.')
        lines=[lines[0]+r'\N'+lines[1 if card=='intro' else 2]]
    duration=4 if card else 12
    for i,line in enumerate(lines):
        ass+=f"Dialogue: 0,0:00:{i*4:02}.00,0:00:{(i+1)*4:02}.00,{'Body' if i==1 else 'Hero'},,0,0,0,,{{\\fad(250,250)}}{line}\n"
    (Path(folder)/'promo.ass').write_text(ass,encoding='utf-8-sig')
    vf=f'drawbox=x={w//14}:y={h//9}:w={w*6//7}:h=6:color={accent}:t=fill,drawbox=x={w//14}:y={h*8//9}:w={w*6//7}:h=6:color={secondary}:t=fill,subtitles=promo.ass'
    try:
        subprocess.run([ffmpeg_path(),'-hide_banner','-loglevel','error','-nostdin','-y','-f','lavfi','-i',f'color=c={bg}:s={w}x{h}:r=24','-t',str(duration),'-vf',vf,'-an','-c:v','libx264','-threads','2','-preset','fast','-crf','23','-pix_fmt','yuv420p','-movflags','+faststart',str(Path(out).resolve())],cwd=folder,check=True,timeout=120)
    except (OSError,subprocess.SubprocessError):raise ValueError('Local template rendering failed. Install FFmpeg with subtitle support.') from None
