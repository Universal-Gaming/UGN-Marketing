"""Bounded batches of locally rendered silent promo videos and matching thumbnails."""
import json,subprocess,zipfile,tempfile
from pathlib import Path
from templates import validate_template,render_template
from dependencies import ffmpeg_path
from publishers import MAX_VIDEO

def batch_values(data):
    items=data.get('items')
    if not isinstance(items,list) or not 2<=len(items)<=6:raise ValueError('Choose 2–6 creative variants.')
    if any(not isinstance(i,dict) for i in items):raise ValueError('Invalid creative variant.')
    return [validate_template(i) for i in items]

def render_batch(values,work):
    """Stage fully before registering assets. Explicitly no generation of music."""
    ff=ffmpeg_path();out=[];total=0
    for n,d in enumerate(values,1):
        folder=Path(work)/str(n);folder.mkdir()
        video=folder/'promo.mp4';thumb=folder/'thumbnail.png';card=folder/'card.mp4'
        render_template(d,folder,video)
        # Render a wide composed title/highlight card, independent of video orientation.
        render_template(dict(d,aspect='wide'),folder,card,card='intro')
        try:subprocess.run([ff,'-hide_banner','-loglevel','error','-nostdin','-y','-ss','2','-i',str(card),'-frames:v','1','-threads','1',str(thumb)],check=True,timeout=30)
        except (OSError,subprocess.SubprocessError):raise ValueError('Thumbnail export failed. Verify FFmpeg.') from None
        card.unlink()
        if not video.is_file() or not thumb.is_file() or not 0<video.stat().st_size<=MAX_VIDEO or not 0<thumb.stat().st_size<=10*1024*1024:raise ValueError('Creative output is missing or exceeds limits.')
        total+=video.stat().st_size+thumb.stat().st_size
        if total>150*1024*1024:raise ValueError('Batch exceeds 150 MiB. Use fewer variants.')
        out.append((d,video,thumb))
    return out
