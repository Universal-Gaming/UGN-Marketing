"""Video work, all done on this computer with FFmpeg. Originals are only ever read."""
import os
import re
import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path

from PIL import Image

from . import brand, config, render
from .db import now, session
from .models import Asset, Job, Media, Workspace

SAFE_IN = ["-protocol_whitelist", "file,pipe"]
FORMATS = {"mov,mp4,m4a,3gp,3g2,mj2": "video", "matroska,webm": "video", "avi": "video", "mp3": "audio", "wav": "audio", "ogg": "audio", "flac": "audio", "aac": "audio"}


class Cancelled(Exception):
    pass


class Failed(Exception):
    pass


def ffmpeg():
    p = shutil.which("ffmpeg")
    if p:
        return p
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def probe(path):
    """Length, size and streams, read from FFmpeg's own description of the file."""
    r = subprocess.run([ffmpeg(), "-hide_banner", *SAFE_IN, "-i", str(path)], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    t = r.stderr
    m = re.search(r"Input #0, (.+?), from ", t)
    if not m:
        return None
    kind = FORMATS.get(m[1])
    d = re.search(r"Duration: (\d+):(\d+):([\d.]+)", t)
    v = re.search(r"Stream #0.*?Video: (?!mjpeg|png).*?, (\d{2,5})x(\d{2,5})", t)
    fps = re.search(r"([\d.]+) fps", t)
    out = dict(kind=kind, duration=int(d[1]) * 3600 + int(d[2]) * 60 + float(d[3]) if d else 0, width=int(v[1]) if v else 0,
               height=int(v[2]) if v else 0, fps=min(60, float(fps[1])) if fps and float(fps[1]) > 0 else 30, audio="Audio:" in t)
    rot = re.search(r"rotation of (-?[\d.]+) degrees", t)
    if rot and round(abs(float(rot[1]))) % 180 == 90:
        out["width"], out["height"] = out["height"], out["width"]
    if kind == "video" and not v:
        out["kind"] = "audio" if out["audio"] else None
    return out


def _nice():
    if os.name == "posix":
        os.nice(10)


def run(args, total, job_id=None, cwd=None, share=(0, 1)):
    """Run FFmpeg with an argument list (never a shell), reporting real progress and stopping when cancelled."""
    cmd = [ffmpeg(), "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-progress", "pipe:1", *args]
    flags = {"creationflags": subprocess.BELOW_NORMAL_PRIORITY_CLASS} if os.name == "nt" else {"preexec_fn": _nice}
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", cwd=cwd, **flags)
    err, state = [], {"t": 0.0}
    te = threading.Thread(target=lambda: err.extend(p.stderr.readlines()[-30:]), daemon=True)

    def read():
        for line in p.stdout:
            if line.startswith("out_time_us=") and line.strip()[12:].isdigit():
                state["t"] = int(line[12:]) / 1e6
    tr = threading.Thread(target=read, daemon=True)
    te.start(), tr.start()
    start = time.monotonic()
    try:
        while p.poll() is None:
            time.sleep(.5)
            if job_id:
                with session() as s:
                    j = s.get(Job, job_id)
                    if j.status == "cancelled":
                        raise Cancelled()
                    j.beat = now()
                    j.progress = round(share[0] + share[1] * min(.99, state["t"] / max(total, .1)), 3)
            if time.monotonic() - start > config.JOB_TIMEOUT:
                raise Failed("This took longer than the time limit.")
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()
    te.join(5), tr.join(5)
    if p.returncode:
        raise Failed("FFmpeg couldn't finish: " + " ".join(x.strip() for x in err[-3:])[-400:])


# --- subtitles --------------------------------------------------------------------------------
STAMP = r"(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{1,3})"


def parse_subs(text):
    """Reads SRT or WebVTT. Returns [(start, end, words)]."""
    out = []
    for block in re.split(r"\n\s*\n", text.replace("\r", "").lstrip("\ufeff")):
        lines = block.strip().split("\n")
        for i, line in enumerate(lines):
            m = re.match(rf"\s*{STAMP}\s*-->\s*{STAMP}", line)
            if m:
                g = m.groups()
                sec = [int(g[k] or 0) * 3600 + int(g[k + 1]) * 60 + int(g[k + 2]) + int(g[k + 3].ljust(3, "0")) / 1000 for k in (0, 4)]
                words = "\n".join(lines[i + 1:]).strip()
                if words and sec[1] > sec[0]:
                    out.append((sec[0], sec[1], words))
                break
    return out


def _t(x, sep=","):
    ms = max(0, round(x * 1000))
    return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02}{sep}{ms % 1000:03}"


def to_srt(cues):
    return "\n".join(f"{i}\n{_t(a)} --> {_t(b)}\n{w}\n" for i, (a, b, w) in enumerate(cues, 1))


def to_vtt(cues):
    return "WEBVTT\n\n" + "\n".join(f"{_t(a, '.')} --> {_t(b, '.')}\n{w}\n" for a, b, w in cues)


# --- the main export --------------------------------------------------------------------------
def even(n):
    return max(2, int(round(n / 2)) * 2)


def merge_shown(parts):
    """What the finished video shows, from what went into it. Unknown stays unknown."""
    out = {"logos": set(), "fbnc": False, "assets": {}, "problems": [], "unknown": []}
    for name, sh in parts:
        if sh is None:
            out["unknown"].append(name)
            continue
        out["logos"] |= set(sh.get("logos", []))
        out["fbnc"] = out["fbnc"] or sh.get("fbnc", False)
        out["assets"] |= sh.get("assets", {})
        out["problems"] += sh.get("problems", [])
        out["unknown"] += sh.get("unknown", [])
    out["logos"] = sorted(out["logos"])
    out["unknown"] = sorted(set(out["unknown"]))
    return out


def export(job_id, spec, ws_id, user_id):
    tmp = config.TMP / f"job-{job_id}-{uuid.uuid4().hex[:6]}"
    tmp.mkdir(parents=True)
    try:
        W, H = even(spec["w"]), even(spec["h"])
        args, chains, segs, parts, total, n = [], [], spec["segments"], [], 0.0, 0
        with session() as s:
            srcs = {g["media_id"]: s.get(Media, g["media_id"]) for g in segs}
            music = s.get(Media, spec["music_id"]) if spec.get("music_id") else None
            subs = s.get(Media, spec["subs_id"]) if spec.get("subs_id") else None
            fbnc = brand.current_logo(s, None)
            wm = s.get(Asset, spec["watermark"]["asset_id"]) if spec.get("watermark") else None
            card = None
            if spec.get("end_card"):
                workspace = s.get(Workspace, ws_id)
                voice = workspace.voice or {} if workspace else {}
                im, shown = render.end_card(s, W, H, spec["end_card"], line1=(voice.get("full_name") or (workspace.name if workspace else "Your community"))[:40], line2=(voice.get("cta") or "Learn more")[:40], url=voice.get("website", "")[:80])
                im.save(tmp / "card.png")
                card = float(spec.get("end_seconds", 4))
                parts.append(("end card", shown))
            if wm:
                render.open_asset(wm).save(tmp / "wm.png")
                parts.append(("watermark", {"logos": [wm.partner_id] if wm.partner_id else [], "fbnc": wm.partner_id is None and wm.kind == "logo", "assets": {str(wm.id): wm.sha256}}))
        info = {i: probe(config.MEDIA / m.path) for i, m in srcs.items()}
        if any(not i or i["kind"] != "video" for i in info.values()):
            raise Failed("One of the clips can't be read as a video.")
        fps = round(max(24, min(60, max(i["fps"] for i in info.values()))), 3)
        for i, m in srcs.items():
            parts.append((m.name, m.shown))
        mode = spec.get("mode", "crop")
        if mode == "brand":
            render.gradient(W, H, ["#2b1658", "#130f1d", "#0b0812"], 90).convert("RGB").save(tmp / "bg.png")

        cues, all_cues = [], parse_subs((config.MEDIA / subs.path).read_text(encoding="utf-8", errors="replace")) if subs else []
        for k, g in enumerate(segs):
            i = info[g["media_id"]]
            a = max(0.0, float(g.get("start") or 0))
            b = min(i["duration"], float(g.get("end") or i["duration"]))
            d = b - a
            if d < .1:
                raise Failed(f"Clip {k + 1} is empty. Check its start and end.")
            args += ["-ss", f"{a:.3f}", "-t", f"{d:.3f}", *SAFE_IN, "-i", str(config.MEDIA / srcs[g["media_id"]].path)]
            base = f"[{n}:v:0]fps={fps},"
            cx, cy = float(g.get("cx", spec.get("cx", .5))), float(g.get("cy", spec.get("cy", .5)))
            if mode == "crop":
                chains.append(f"{base}scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H}:(iw-ow)*{cx:.3f}:(ih-oh)*{cy:.3f},setsar=1,format=yuv420p[v{k}]")
            elif mode == "blur":
                sw, sh = even(W / 8), even(H / 8)
                chains.append(f"{base}split[f{k}][b{k}];[b{k}]scale={sw}:{sh}:force_original_aspect_ratio=increase,crop={sw}:{sh},gblur=sigma=5,eq=brightness=-0.12,scale={W}:{H}[c{k}];"
                              f"[f{k}]scale={W}:{H}:force_original_aspect_ratio=decrease:flags=lanczos[g{k}];[c{k}][g{k}]overlay=(W-w)/2:(H-h)/2,setsar=1,format=yuv420p[v{k}]")
            elif mode == "brand":
                chains.append(f"movie=bg.png,scale={W}:{H}[c{k}];{base}scale={W}:{H}:force_original_aspect_ratio=decrease:flags=lanczos[g{k}];[c{k}][g{k}]overlay=(W-w)/2:(H-h)/2,setsar=1,format=yuv420p[v{k}]")
            else:
                chains.append(f"{base}scale={W}:{H}:force_original_aspect_ratio=decrease:flags=lanczos,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=0x0b0812,setsar=1,format=yuv420p[v{k}]")
            # tiny audio fades at each cut stop clicks
            e = min(.04, d / 4)
            if i["audio"]:
                chains.append(f"[{n}:a:0]aresample=48000,aformat=channel_layouts=stereo,afade=t=in:d={e},afade=t=out:st={d - e:.3f}:d={e},apad=whole_dur={d:.3f},atrim=0:{d:.3f},asetpts=PTS-STARTPTS[a{k}]")
            else:
                chains.append(f"anullsrc=r=48000:cl=stereo,atrim=0:{d:.3f}[a{k}]")
            if subs and subs_for(spec, g):
                cues += [(max(x, a) - a + total, min(y, b) - a + total, w) for x, y, w in all_cues if y > a and x < b]
            n += 1
            total += d
        chains.append("".join(f"[v{k}][a{k}]" for k in range(len(segs))) + f"concat=n={len(segs)}:v=1:a=1[v][a]")
        v, a = "v", "a"
        if cues:
            (tmp / "subs.srt").write_text(to_srt([(x, y, w.replace("{", "(").replace("}", ")").replace("\\", "/")) for x, y, w in cues]), encoding="utf-8")
            shutil.copy(render.FONTS["sora700"], tmp / "sora700.ttf")
            # subtitle units are 288ths of the height
            size, margin = .052 * min(W, H) * 288 / H, (.17 if H > W else .07) * 288
            st = f"FontName=Sora,FontSize={size:.1f},PrimaryColour=&H00FFFFFF,OutlineColour=&HC0180812,BorderStyle=1,Outline={size / 9:.1f},Shadow=0,MarginV={margin:.0f},Alignment=2"
            chains.append(f"[{v}]subtitles=subs.srt:original_size={W}x{H}:fontsdir=.:force_style='{st}'[vs]")
            v = "vs"
        if wm:
            size = float(spec["watermark"].get("size", .16)) * min(W, H)
            pos = spec["watermark"].get("pos", "tr")
            mx, my = .04 * W, (.08 if H > W else .04) * H
            x = f"{mx:.0f}" if pos[1] == "l" else f"W-w-{mx:.0f}"
            y = f"{my:.0f}" if pos[0] == "t" else f"H-h-{(.2 if H > W else .04) * H:.0f}"
            chains.append(f"movie=wm.png,scale={size:.0f}:{size:.0f}:force_original_aspect_ratio=decrease[wm];[{v}][wm]overlay={x}:{y},format=yuv420p[vw]")
            v = "vw"
        main = total
        if music:
            args += [*SAFE_IN, "-stream_loop", "-1", "-i", str(config.MEDIA / music.path)]
            mv = float(spec.get("music_volume", 1))
            chains.append(f"[{n}:a:0]aresample=48000,aformat=channel_layouts=stereo,volume={mv:.2f},atrim=0:{main:.3f},asetpts=PTS-STARTPTS[mu]")
            if spec.get("music_mode") == "mix":
                chains.append(f"[{a}]volume={float(spec.get('volume', 1)):.2f}[a1];[a1][mu]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[am]")
            else:
                chains.append(f"[{a}]anullsink;[mu]anull[am]")
            a = "am"
            n += 1
        elif float(spec.get("volume", 1)) != 1:
            chains.append(f"[{a}]volume={float(spec['volume']):.2f},alimiter=limit=0.95[av]")
            a = "av"
        if spec.get("loudness"):
            chains.append(f"[{a}]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[al]")
            a = "al"
        fi, fo = min(float(spec.get("fade_in") or 0), main / 2), min(float(spec.get("fade_out") or 0), main / 2)
        if card:
            x = min(.5, main / 2)
            chains.append(f"[{v}]fps={fps},settb=AVTB,format=yuv420p[vm];movie=card.png,loop=loop=-1:size=1:start=0,fps={fps},trim=0:{card + x:.3f},setpts=PTS-STARTPTS,setsar=1,settb=AVTB,format=yuv420p[vc];"
                          f"[vm][vc]xfade=transition=fade:duration={x:.3f}:offset={main - x:.3f}[vx]")
            v, total = "vx", main + card
            chains.append(f"[{a}]afade=t=out:st={max(0, main - 1):.3f}:d={min(1, main):.3f},apad=whole_dur={total:.3f}[ax]")
            a = "ax"
        if fi:
            chains.append(f"[{v}]fade=t=in:d={fi}[vi];[{a}]afade=t=in:d={fi}[ai]")
            v, a = "vi", "ai"
        if fo:
            chains.append(f"[{v}]fade=t=out:st={total - fo:.3f}:d={fo}[vo];[{a}]afade=t=out:st={total - fo:.3f}:d={fo}[ao]")
            v, a = "vo", "ao"
        out = tmp / "out.mp4"
        q = {"small": "26", "normal": "21", "high": "17"}.get(spec.get("quality"), "21")
        rate = []
        if spec.get("max_mb"):  # aim under a size limit such as Discord's
            kb = max(150, int(float(spec["max_mb"]) * 8192 * .93 / total) - 128)
            rate = ["-maxrate", f"{kb}k", "-bufsize", f"{kb}k"]
        args += ["-filter_complex", ";".join(chains), "-map", f"[{v}]", "-map", f"[{a}]", "-t", f"{total:.3f}", "-c:v", "libx264", "-preset", "medium", "-crf", q, *rate,
                 "-pix_fmt", "yuv420p", "-threads", config.FFMPEG_THREADS, "-c:a", "aac", "-b:a", "128k" if rate else "192k", "-ar", "48000", "-movflags", "+faststart", "-map_metadata", "-1", str(out)]
        run(args, total, job_id, cwd=tmp)
        if spec.get("max_mb") and out.stat().st_size > float(spec["max_mb"]) * 1024 * 1024:
            raise Failed(f"The result is still over {spec['max_mb']} MB. Make it shorter or pick a smaller size.")
        with session() as s:
            j = s.get(Job, job_id)
            if j.status == "cancelled":
                raise Cancelled()
            m = store(s, out, ws_id, spec.get("name") or "video.mp4", user_id, origin="video", parent_id=segs[0]["media_id"],
                      campaign_id=srcs[segs[0]["media_id"]].campaign_id, shown=merge_shown(parts))
            return {"media_id": m.id}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def subs_for(spec, g):
    """Subtitles belong to one clip; they follow that clip through the cuts."""
    return not spec.get("subs_media") or spec["subs_media"] == g["media_id"]


def still(job_id, spec, ws_id, user_id):
    """One frame as a picture."""
    with session() as s:
        m = s.get(Media, spec["media_id"])
    out = config.TMP / f"still-{uuid.uuid4().hex}.png"
    try:
        run(["-ss", f"{max(0, float(spec.get('at', 0))):.3f}", *SAFE_IN, "-i", str(config.MEDIA / m.path), "-frames:v", "1", str(out)], 1, job_id)
        if not out.exists():
            raise Failed("There is no picture at that time.")
        with session() as s:
            r = store(s, out, ws_id, f"{Path(m.name).stem} thumbnail.png", user_id, origin="video", parent_id=m.id, campaign_id=m.campaign_id, shown=m.shown)
            return {"media_id": r.id}
    finally:
        out.unlink(missing_ok=True)


def audio(job_id, spec, ws_id, user_id):
    with session() as s:
        m = s.get(Media, spec["media_id"])
    out = config.TMP / f"audio-{uuid.uuid4().hex}.mp3"
    try:
        run([*SAFE_IN, "-i", str(config.MEDIA / m.path), "-vn", "-c:a", "libmp3lame", "-q:a", "2", str(out)], m.duration, job_id)
        with session() as s:
            r = store(s, out, ws_id, f"{Path(m.name).stem} sound.mp3", user_id, origin="video", parent_id=m.id, campaign_id=m.campaign_id)
            return {"media_id": r.id}
    finally:
        out.unlink(missing_ok=True)


# --- putting files in the library --------------------------------------------------------------
IMG = {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp", "GIF": ".gif"}


def store(s, src: Path, ws_id, name, user_id, origin="upload", parent_id=None, campaign_id=None, shown=None, **kw):
    """Works out what the file really is from its contents, then keeps it unchanged."""
    name = re.sub(r"[\x00-\x1f/\\<>:\"|?*]", "_", name)[-200:].strip() or "file"
    mime = {".mp4": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm", ".mkv": "video/x-matroska", ".avi": "video/x-msvideo", ".m4v": "video/mp4",
            ".mp3": "audio/mpeg", ".wav": "audio/wav", ".ogg": "audio/ogg", ".flac": "audio/flac", ".m4a": "audio/mp4", ".aac": "audio/aac"}
    w = h = dur = 0
    ext = Path(name).suffix.lower()
    kind = None
    if ext in (".srt", ".vtt"):
        if src.stat().st_size < 2_000_000 and parse_subs(src.read_text(encoding="utf-8", errors="replace")):
            kind, mt = "subtitle", "text/plain"
    else:
        try:
            with Image.open(src) as im:
                if im.format in IMG:
                    im.verify()
                    kind, ext, mt, (w, h) = "image", IMG[im.format], Image.MIME[im.format], im.size
        except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
            pass
        if not kind and ext in mime:
            i = probe(src)
            if i and i["kind"]:
                kind, mt, w, h, dur = i["kind"], mime[ext], i["width"], i["height"], i["duration"]
    if not kind:
        raise Failed("This file type isn't supported, or the file is damaged. Use PNG, JPG, WebP, GIF, MP4, MOV, WebM, MP3, WAV, SRT or VTT.")
    d = config.MEDIA / str(ws_id)
    d.mkdir(exist_ok=True)
    key = uuid.uuid4().hex
    digest = brand.sha(src)
    rel = f"{ws_id}/{key}{ext}"
    shutil.copyfile(src, config.MEDIA / rel)
    prev = ""
    try:
        pv = f"{ws_id}/{key}.preview.webp"
        if kind == "image":
            with Image.open(src) as im:
                im = im.convert("RGBA" if "A" in im.getbands() or im.mode == "P" else "RGB")
                im.thumbnail((640, 640))
                im.save(config.MEDIA / pv, quality=82)
            prev = pv
        elif kind == "video":
            t = config.TMP / f"{key}.png"
            run(["-ss", f"{min(1, dur / 3):.2f}", *SAFE_IN, "-i", str(src), "-frames:v", "1", "-vf", "scale=640:640:force_original_aspect_ratio=decrease", str(t)], 1)
            with Image.open(t) as im:
                im.convert("RGB").save(config.MEDIA / pv, quality=80)
            t.unlink()
            prev = pv
    except (OSError, Failed):
        pass
    m = Media(workspace_id=ws_id, campaign_id=campaign_id, kind=kind, name=name if Path(name).suffix else name + ext, path=rel, preview=prev, mime=mt,
              size=src.stat().st_size, width=w, height=h, duration=dur, sha256=digest, origin=origin, parent_id=parent_id, shown=shown, created_by=user_id, **kw)
    s.add(m)
    s.flush()
    return m
