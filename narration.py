"""Windows-installed offline speech voices. No cloud TTS or music."""
import json,os,re,shutil,subprocess,wave
from pathlib import Path
PS=r'''
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Speech
$d = [Console]::In.ReadToEnd() | ConvertFrom-Json
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
  $voices = @($s.GetInstalledVoices() | Where-Object {$_.Enabled} | ForEach-Object {$_.VoiceInfo.Name})
  if ($d.action -eq 'voices') { ConvertTo-Json -InputObject $voices -Compress; exit 0 }
  if ($d.voice -and ($voices -notcontains $d.voice)) { throw 'Unavailable voice' }
  if ($d.voice) { $s.SelectVoice([string]$d.voice) }
  $s.Rate = [int]$d.rate
  $s.SetOutputToWaveFile([string]$d.path)
  $s.Speak([string]$d.text)
  $s.SetOutputToNull()
} finally { $s.Dispose() }
'''
def speech_call(data):
    if os.name!='nt':raise ValueError('Offline narration requires Windows desktop speech voices.')
    try:
        result=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',PS],input=json.dumps(data,ensure_ascii=True).encode('ascii'),capture_output=True,check=True,timeout=120)
        return result.stdout.decode('utf-8-sig',errors='replace').strip()
    except (OSError,subprocess.SubprocessError):raise ValueError('Windows speech voice is unavailable. Install a desktop speech voice in Windows settings.') from None
def voices():
    try:
        values=json.loads(speech_call({'action':'voices'}))
        return values if isinstance(values,list) else [values] if isinstance(values,str) else []
    except (ValueError,TypeError):return []
def synthesize(data,path):
    text=data.get('text');voice=data.get('voice','');rate=data.get('rate',0)
    if not isinstance(text,str) or not 1<=len(text.strip())<=1500 or not isinstance(voice,str) or len(voice)>150 or type(rate)!=int or not -5<=rate<=5:raise ValueError('Enter narration (1–1500 characters), a voice and a valid rate.')
    speech_call({'action':'speak','path':str(Path(path).resolve()),'text':text.strip(),'voice':voice,'rate':rate})
    try:
        with wave.open(str(path),'rb') as w:duration=w.getnframes()/w.getframerate()
        if not 0<duration<=240:raise ValueError('Narration must be shorter than four minutes.')
        return duration
    except (OSError,wave.Error,ZeroDivisionError):raise ValueError('Windows did not produce a valid WAV file.') from None
def ffmpeg_path():
    ff=shutil.which('ffmpeg')
    if not ff:
        try:import imageio_ffmpeg;ff=imageio_ffmpeg.get_ffmpeg_exe()
        except ImportError:raise ValueError('Install FFmpeg or use the WAV download.')
    return ff
def mux(src,wav,dest,duration):
    ff=ffmpeg_path()
    try:
        info=subprocess.run([ff,'-hide_banner','-i',str(src)],capture_output=True,timeout=20).stderr.decode(errors='replace')
        match=re.search(r'Duration: (\d+):(\d+):(\d+(?:\.\d+)?)',info)
        if not match:raise ValueError('Cannot determine video duration. Choose a standard MP4.')
        h,m,s=map(float,match.groups());length=h*3600+m*60+s
        if duration>length+.01:raise ValueError(f'Narration is {duration:.1f}s but video is {length:.1f}s. Shorten the script or assemble a longer video.')
        subprocess.run([ff,'-hide_banner','-loglevel','error','-nostdin','-y','-i',str(src),'-i',str(wav),'-map','0:v:0','-map','1:a:0','-c:v','copy','-c:a','aac','-af','apad','-shortest','-movflags','+faststart',str(dest)],check=True,timeout=300)
    except (OSError,subprocess.SubprocessError):raise ValueError('Local narration mux failed; try another MP4.') from None
