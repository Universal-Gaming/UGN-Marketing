"""Plain-text subtitle validation and deterministic SRT output."""
import math

def timestamp(ms):
    seconds,ms=divmod(ms,1000);minutes,seconds=divmod(seconds,60);hours,minutes=divmod(minutes,60)
    return f'{hours:02}:{minutes:02}:{seconds:02},{ms:03}'
def srt(cues):
    if not isinstance(cues,list) or not 1<=len(cues)<=60:raise ValueError('Enter 1–60 timed captions.')
    entries=[];last=0
    for i,c in enumerate(cues,1):
        if not isinstance(c,dict):raise ValueError('Invalid subtitle cue.')
        start,end,text=c.get('start'),c.get('end'),c.get('text')
        if any(type(v) not in (int,float) or not math.isfinite(v) or not 0<=v<=14400 for v in (start,end)):raise ValueError('Caption timings must be numeric seconds, up to four hours.')
        start,end=round(start*1000),round(end*1000)
        if start<last or end-start<100:raise ValueError('Captions must be chronological, non-overlapping and at least 0.1 seconds long.')
        if not isinstance(text,str) or not 1<=len(text.strip())<=200 or any(c in text for c in '<>{}\\') or any(ord(c)<32 and c not in '\r\n\t' for c in text):raise ValueError('Use 1–200 characters of plain subtitle text, without markup.')
        text='\n'.join(line.strip() for line in text.splitlines() if line.strip())
        if not text:raise ValueError('Caption text is empty.')
        entries.append(f'{i}\n{timestamp(start)} --> {timestamp(end)}\n{text}\n')
        last=end
    return '\n'.join(entries)
