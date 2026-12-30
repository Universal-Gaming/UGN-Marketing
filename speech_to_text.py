"""Offline English transcription with the approved installation-local Whisper CPU CLI."""
import re,subprocess
from pathlib import Path
from model_setup import whisper_paths,whisper_ready
from dependencies import ffmpeg_path
from timeline import probe

def transcribe(src,folder,root):
    if not whisper_ready(root):raise ValueError('Install the local Whisper English model and CPU runtime in System first.')
    ff=ffmpeg_path();duration,audio=probe(ff,src)
    if not audio or not 0<duration<=240:raise ValueError('Choose a video with audio up to four minutes.')
    folder=Path(folder);wav=folder/'speech.wav';base=folder/'transcript';exe,model=whisper_paths(root)
    try:
        subprocess.run([ff,'-hide_banner','-loglevel','error','-nostdin','-y','-i',str(src),'-map','0:a:0','-vn','-ac','1','-ar','16000','-c:a','pcm_s16le',str(wav)],check=True,timeout=120)
        subprocess.run([str(exe.resolve()),'-m',str(model.resolve()),'-f',str(wav.resolve()),'-l','en','-ng','-osrt','-of',str(base.resolve()),'-t','4'],cwd=exe.parent,check=True,capture_output=True,timeout=900)
    except (OSError,subprocess.SubprocessError):raise ValueError('Local speech recognition failed. Check CPU compatibility, tools and source audio.') from None
    out=base.with_suffix('.srt')
    if not out.is_file() or out.stat().st_size>1024*1024:raise ValueError('No valid subtitle output.')
    raw=out.read_text(encoding='utf-8-sig',errors='replace')
    if not re.search(r'\d\d:\d\d:\d\d,\d{3}\s+-->\s+\d\d:\d\d:\d\d,\d{3}',raw):raise ValueError('No speech detected or subtitle timing unavailable.')
    return out,raw
