"""Library, brand registry, partners, designs and video."""
import io
import json
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from .. import brand, config, render, rules, video
from ..core import Ctx, ctx, day, notify, row, slugify
from ..models import Asset, Campaign, Design, Job, Media, Partner, Post, Variant, Workspace

r = APIRouter()
SAFE = {"X-Content-Type-Options": "nosniff", "Content-Security-Policy": "default-src 'none'; img-src 'self'; media-src 'self'; style-src 'unsafe-inline'; sandbox", "Cache-Control": "private, max-age=3600"}


async def receive(req: Request, limit) -> Path:
    """Stream an upload to a temporary file, stopping the moment it is too big."""
    if int(req.headers.get("content-length") or 0) > limit:
        raise HTTPException(413, f"That file is over the {limit // 1048576:,} MB limit.")
    p, n = config.TMP / f"up-{uuid.uuid4().hex}", 0
    try:
        with open(p, "wb") as f:
            async for chunk in req.stream():
                n += len(chunk)
                if n > limit:
                    raise HTTPException(413, f"That file is over the {limit // 1048576:,} MB limit.")
                f.write(chunk)
        if not n:
            raise HTTPException(400, "The file is empty.")
        return p
    except BaseException:
        p.unlink(missing_ok=True)
        raise


# --- library -----------------------------------------------------------------------------------
def mview(m):
    return row(m, "path", "preview") | {"has_preview": bool(m.preview)}


@r.get("/ws/{ws}/media")
def media(ws: int, kind: str = "", q: str = "", folder: str = "", campaign: int = 0, archived: bool = False, page: int = Query(1, ge=1), c: Ctx = Depends(ctx)):
    c.need(ws, "view")
    x = select(Media).where(Media.workspace_id == ws, Media.archived == archived)
    if kind:
        x = x.where(Media.kind.in_(kind.split(",")))
    if folder:
        x = x.where(Media.folder == folder)
    if campaign:
        x = x.where(Media.campaign_id == campaign)
    if q:
        from sqlalchemy import String, cast
        x = x.where(Media.name.icontains(q, autoescape=True) | cast(Media.tags, String).icontains(q, autoescape=True))
    rows = c.s.scalars(x.order_by(Media.id.desc()).offset((page - 1) * 60).limit(61)).all()
    folders = sorted(f for f in c.s.scalars(select(Media.folder).where(Media.workspace_id == ws).distinct()) if f)
    return {"items": [mview(m) for m in rows[:60]], "more": len(rows) > 60, "folders": folders}


@r.post("/ws/{ws}/media")
async def upload(ws: int, req: Request, name: str = Query(max_length=260), folder: str = Query("", max_length=120), campaign_id: int | None = None, c: Ctx = Depends(ctx)):
    from starlette.concurrency import run_in_threadpool
    c.need(ws, "create")
    if campaign_id and getattr(c.s.get(Campaign, campaign_id), "workspace_id", None) != ws:
        raise HTTPException(400, "Unknown campaign")
    p = await receive(req, config.MAX_UPLOAD)
    try:
        def work():
            same = c.s.scalar(select(Media).where(Media.workspace_id == ws, Media.sha256 == brand.sha(p), Media.archived.is_(False)))
            if same:
                return mview(same) | {"duplicate": True}
            try:
                m = video.store(c.s, p, ws, name, c.user.id, folder=folder, campaign_id=campaign_id)
            except video.Failed as e:
                raise HTTPException(400, str(e))
            if m.kind in ("audio", "subtitle"):
                m.shown = {"logos": [], "fbnc": False}
            c.audit("media.upload", m.name, m.sha256[:12], ws)
            return mview(m)
        return await run_in_threadpool(work)
    finally:
        p.unlink(missing_ok=True)


@r.get("/media/{id}")
def one(id: int, c: Ctx = Depends(ctx)):
    m = c.fetch(Media, id)
    d = mview(m)
    used = []
    for p in c.s.scalars(select(Post).where(Post.workspace_id == m.workspace_id)):
        if m.id in (p.media or []) or any(m.id in (v.media or []) for v in c.s.scalars(select(Variant).where(Variant.post_id == p.id, Variant.media.is_not(None)))):
            used.append({"id": p.id, "title": p.title, "status": p.status})
    d["used"] = used
    if m.parent_id:
        par = c.s.get(Media, m.parent_id)
        d["parent"] = par.name if par else None
    if m.kind == "subtitle":
        d["text"] = (config.MEDIA / m.path).read_text(encoding="utf-8", errors="replace")
    return d


@r.get("/media/{id}/{what}")
def file(id: int, what: str, c: Ctx = Depends(ctx)):
    m = c.fetch(Media, id)
    if what == "preview" and m.preview:
        return FileResponse(config.MEDIA / m.preview, media_type="image/webp", headers=SAFE)
    if what in ("file", "download"):
        return FileResponse(config.MEDIA / m.path, media_type=m.mime, headers=SAFE, filename=m.name, content_disposition_type="attachment" if what == "download" else "inline")
    if what == "vtt" and m.kind == "subtitle":
        return Response(video.to_vtt(video.parse_subs((config.MEDIA / m.path).read_text(encoding="utf-8", errors="replace"))), media_type="text/vtt", headers=SAFE)
    raise HTTPException(404, "Not found")


class MediaIn(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=260)
    folder: str | None = Field(None, max_length=120)
    tags: list[str] | None = None
    alt: str | None = Field(None, max_length=1000)
    licence: str | None = Field(None, max_length=2000)
    campaign_id: int | None = None
    archived: bool | None = None
    logos: list[int] | None = None  # which partner logos a person can see
    fbnc: bool = False


@r.patch("/media/{id}")
def edit_media(id: int, b: MediaIn, c: Ctx = Depends(ctx)):
    m = c.fetch(Media, id, "create")
    for k in ("name", "folder", "alt", "licence", "archived"):
        if getattr(b, k) is not None:
            setattr(m, k, getattr(b, k))
    if b.tags is not None:
        m.tags = [t[:40] for t in b.tags[:30]]
    if "campaign_id" in b.model_fields_set:
        if b.campaign_id and getattr(c.s.get(Campaign, b.campaign_id), "workspace_id", None) != m.workspace_id:
            raise HTTPException(400, "Unknown campaign")
        m.campaign_id = b.campaign_id
    if b.logos is not None:
        if m.origin == "design" and not (m.shown or {}).get("unknown"):
            raise HTTPException(409, "This came from the designer, so the studio already knows which logos it shows.")
        old = m.shown or {}
        ids = {p.id for p in c.s.scalars(select(Partner))}
        # what the studio placed itself always counts, whatever is ticked
        placed = {a.partner_id for a in (c.s.get(Asset, int(i)) for i in old.get("assets", {})) if a and a.partner_id}
        m.shown = {**old, "logos": sorted((set(b.logos) & ids) | placed), "fbnc": b.fbnc, "unknown": [], "by": c.user.id}
        c.audit("media.logos_declared", m.name, json.dumps(m.shown["logos"]), m.workspace_id)
    return mview(m)


class SubText(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    text: str = Field(max_length=1_000_000)


@r.post("/ws/{ws}/subtitles")
def save_subs(ws: int, b: SubText, c: Ctx = Depends(ctx)):
    """Edited subtitles are saved as a new file, so the earlier version stays."""
    c.need(ws, "create")
    cues = video.parse_subs(b.text)
    if not cues:
        raise HTTPException(400, "No subtitles found. Each one needs a line like 00:00:01,000 --> 00:00:03,000 with the words under it.")
    p = config.TMP / f"{uuid.uuid4().hex}.srt"
    p.write_text(video.to_srt(cues), encoding="utf-8")
    try:
        m = video.store(c.s, p, ws, Path(b.name).stem + ".srt", c.user.id, shown={"logos": [], "fbnc": False})
        return mview(m) | {"cues": len(cues)}
    finally:
        p.unlink(missing_ok=True)


# --- video jobs ---------------------------------------------------------------------------------
class Seg(BaseModel):
    media_id: int
    start: float = Field(0, ge=0)
    end: float | None = Field(None, gt=0)
    cx: float = Field(.5, ge=0, le=1)
    cy: float = Field(.5, ge=0, le=1)


class Size(BaseModel):
    label: str = Field("", max_length=40)
    w: int = Field(ge=64, le=3840)
    h: int = Field(ge=64, le=3840)
    mode: str = "crop"


class Mark(BaseModel):
    asset_id: int
    pos: str = Field("tr", pattern="^[tb][lr]$")
    size: float = Field(.16, ge=.05, le=.5)


class ExportIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    segments: list[Seg] = Field(min_length=1, max_length=40)
    sizes: list[Size] = Field(min_length=1, max_length=8)
    subs_id: int | None = None
    subs_media: int | None = None
    music_id: int | None = None
    music_mode: str = Field("replace", pattern="^(replace|mix)$")
    music_volume: float = Field(1, ge=0, le=3)
    volume: float = Field(1, ge=0, le=3)
    loudness: bool = False
    fade_in: float = Field(0, ge=0, le=10)
    fade_out: float = Field(0, ge=0, le=10)
    end_card: str | None = Field(None, pattern="^(fbnc|partners)$")
    end_seconds: float = Field(4, ge=2, le=15)
    watermark: Mark | None = None
    quality: str = Field("normal", pattern="^(small|normal|high)$")
    max_mb: float | None = Field(None, ge=2, le=4000)


@r.post("/ws/{ws}/video/export")
def export(ws: int, b: ExportIn, c: Ctx = Depends(ctx)):
    c.need(ws, "create")

    def own(i, kind):
        m = c.s.get(Media, i)
        if not m or m.workspace_id != ws or m.kind != kind:
            raise HTTPException(400, f"Pick a {kind} from this workspace's library.")
    for g in b.segments:
        own(g.media_id, "video")
    if b.subs_id:
        own(b.subs_id, "subtitle")
    if b.music_id:
        own(b.music_id, "audio")
    if b.watermark:
        a = c.s.get(Asset, b.watermark.asset_id)
        if not a or a.status != "approved":
            raise HTTPException(400, "The watermark has to be an approved logo.")
    if b.end_card == "partners" and brand.strip_logos(c.s)[1]:
        raise HTTPException(409, "No approved logo for " + ", ".join(brand.strip_logos(c.s)[1]) + ".")
    ids = []
    for z in b.sizes:
        if z.mode not in ("crop", "fit", "blur", "brand"):
            raise HTTPException(400, "Unknown way to fit the picture")
        nm = f"{b.name} {z.label or f'{z.w}x{z.h}'}".strip()
        spec = b.model_dump(exclude={"sizes"}) | {"op": "export", "w": z.w, "h": z.h, "mode": z.mode, "name": nm + ".mp4"}
        j = Job(queue="video", workspace_id=ws, label=nm, payload=spec, user_id=c.user.id)
        c.s.add(j)
        c.s.flush()
        ids.append(j.id)
    c.audit("video.export", b.name, f"{len(ids)} versions", ws)
    return {"jobs": ids}


class Tool(BaseModel):
    op: str = Field(pattern="^(still|audio)$")
    media_id: int
    at: float = Field(0, ge=0)


@r.post("/ws/{ws}/video/tool")
def tool(ws: int, b: Tool, c: Ctx = Depends(ctx)):
    c.need(ws, "create")
    m = c.fetch(Media, b.media_id, "create")
    if m.workspace_id != ws or m.kind != "video":
        raise HTTPException(400, "Pick a video from this workspace's library.")
    j = Job(queue="video", workspace_id=ws, label=f"{'Thumbnail' if b.op == 'still' else 'Sound'} from {m.name}", payload=b.model_dump(), user_id=c.user.id)
    c.s.add(j)
    c.s.flush()
    return {"jobs": [j.id]}


@r.get("/ws/{ws}/jobs")
def jobs(ws: int, queue: str = "video", c: Ctx = Depends(ctx)):
    c.need(ws, "view")
    return [row(j, "payload", "key") for j in c.s.scalars(select(Job).where(Job.workspace_id == ws, Job.queue == queue).order_by(Job.id.desc()).limit(40))]


@r.post("/jobs/{id}/cancel")
def cancel(id: int, c: Ctx = Depends(ctx)):
    j = c.fetch(Job, id, "create")
    if j.queue == "publish":
        raise HTTPException(400, "Unschedule the post instead.")
    if j.status not in ("queued", "running"):
        raise HTTPException(409, "That job has already finished.")
    j.status, j.key = "cancelled", None
    return row(j, "payload")


# --- brand registry ------------------------------------------------------------------------------
@r.get("/brand")
def registry(c: Ctx = Depends(ctx)):
    parts = {p.id: p.name for p in c.s.scalars(select(Partner))}
    out = [row(a) | {"owner": parts.get(a.partner_id, "Main brand"), "intact": brand.intact(a)} for a in c.s.scalars(select(Asset).order_by(Asset.partner_id, Asset.id.desc()))]
    ros = brand.roster(c.s)
    _, miss = brand.strip_logos(c.s)
    return {"assets": out, "roster": [{"id": p.id, "name": p.name} for p in ros], "missing": miss,
            "current": {str(p or 0): getattr(brand.current_logo(c.s, p), "id", None) for p in [None, *parts]}}


@r.get("/brand/{id}/file")
def asset_file(id: int, c: Ctx = Depends(ctx)):
    a = c.s.get(Asset, id)
    if not a or not a.path or not (config.BRAND / a.path).exists():
        raise HTTPException(404, "The original file is missing.")
    return FileResponse(config.BRAND / a.path, media_type=a.mime, headers=SAFE, filename=a.source_filename, content_disposition_type="inline")


@r.post("/brand")
async def add_asset(req: Request, name: str = Query(min_length=1, max_length=160), filename: str = Query(max_length=260), partner_id: int | None = None, kind: str = "logo", c: Ctx = Depends(ctx)):
    c.need_network("brand")
    if kind not in ("logo", "mascot"):
        raise HTTPException(400, "Unknown kind")
    if partner_id and not c.s.get(Partner, partner_id):
        raise HTTPException(400, "Unknown partner")
    p = await receive(req, 40 * 1048576)
    try:
        a = brand.register(c.s, p, partner_id, name, kind, filename=Path(filename).name)
        c.audit("brand.upload", f"{a.name} v{a.version}", a.sha256[:12])
        return row(a)
    except (OSError, SyntaxError):
        raise HTTPException(400, "Logos need to be PNG, JPG or WebP.")
    finally:
        p.unlink(missing_ok=True)


class AssetIn(BaseModel):
    status: str | None = None
    name: str | None = Field(None, min_length=1, max_length=160)
    usage: str | None = None
    background: str | None = Field(None, pattern="^#[0-9a-fA-F]{6}$")
    min_px: int | None = Field(None, ge=20, le=1000)
    restrictions: str | None = None


@r.patch("/brand/{id}")
def edit_asset(id: int, b: AssetIn, c: Ctx = Depends(ctx)):
    c.need_network("brand")
    a = c.s.get(Asset, id)
    if not a:
        raise HTTPException(404, "Not found")
    if b.status == "approved" and a.status != "approved":
        if not brand.intact(a):
            raise HTTPException(409, "The original file is missing or has changed, so it can't be approved.")
        if a.kind == "logo":  # one approved logo per brand at a time
            for o in c.s.scalars(select(Asset).where(Asset.partner_id == a.partner_id if a.partner_id else Asset.partner_id.is_(None), Asset.kind == "logo", Asset.status == "approved")):
                o.status = "retired"
    if b.status and b.status not in ("pending", "approved", "retired"):
        raise HTTPException(400, "Unknown status")
    changed = b.status and b.status != a.status
    for k, v in b.model_dump(exclude_none=True).items():
        setattr(a, k, v)
    c.audit("brand.edit", f"{a.name} v{a.version}", b.model_dump_json(exclude_none=True))
    if changed:
        c.s.flush()
        flag_affected(c, f"{a.name} is now {a.status}")
    return row(a)


# --- partners -------------------------------------------------------------------------------------
class PartnerIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    aliases: list[str] = []
    description: str = ""
    website: str = Field("", max_length=300, pattern=r"^(https?://\S+)?$")
    discord: str = Field("", max_length=300)
    location: str = Field("", max_length=120)
    contact: str = ""
    approvers: str = ""
    status: str = "pending"
    joined: str = ""

    def tidy(self):
        if self.status not in ("pending", "active", "left"):
            raise HTTPException(400, "Unknown status")
        if self.discord and not rules.invite(self.discord):
            raise HTTPException(400, "That isn't a Discord invite link.")
        self.joined = day(self.joined)
        self.aliases = [a.strip() for a in self.aliases if len(a.strip()) > 1]
        return self.model_dump()


def flag_affected(c, why):
    """When the partner list or a logo changes, point out work that hasn't gone out yet. Published posts are never touched."""
    net = c.network()
    hit = []
    for p in c.s.scalars(select(Post).where(Post.status.in_(("review", "approved", "scheduled")))):
        if rules.post_kind(c.s, p) in rules.NETWORK_KINDS and rules.blocks(rules.check(c.s, p)):
            hit.append(p)
            notify(c.s, p.workspace_id, "create", "brand", f"{why}. “{p.title}” no longer passes the brand check.", f"/posts/{p.id}", [p.created_by])
    ds = [d.name for d in c.s.scalars(select(Design).where(Design.is_template.is_(False))) if any(l["type"] == "strip" for l in d.doc["layers"])]
    if ds and net:
        notify(c.s, net.id, "brand", "brand", f"{why}. Export these designs again: {', '.join(ds[:8])}{' and more' if len(ds) > 8 else ''}.", "/designer")
    return [p.id for p in hit]


@r.get("/partners")
def partners(c: Ctx = Depends(ctx)):
    net = c.network()
    private = c.can(net.id, "partners")
    return [row(p, *([] if private else ["contact", "approvers"])) | {"logo_id": getattr(brand.current_logo(c.s, p.id), "id", None)} for p in c.s.scalars(select(Partner).order_by(Partner.name))]


@r.post("/partners")
def add_partner(b: PartnerIn, c: Ctx = Depends(ctx)):
    c.need_network("partners")
    d, slug = b.tidy(), slugify(b.name)
    if c.s.scalar(select(Partner.id).where(Partner.slug == slug)):
        raise HTTPException(409, "There is already a partner with that name.")
    want, d["status"] = d["status"], "pending"
    p = Partner(slug=slug, **d)
    c.s.add(p)
    c.s.flush()
    ws_slug = slug if not c.s.scalar(select(Workspace.id).where(Workspace.slug == slug)) else f"{slug}-{p.id}"
    c.s.add(Workspace(slug=ws_slug, name=p.name, kind="partner", partner_id=p.id, color="#3d9bff", voice={"description": p.description, "website": p.website, "discord": p.discord}))
    c.audit("partner.add", p.name)
    return row(p) | {"note": "Upload and approve their logo, then set them to active." if want == "active" else ""}


@r.put("/partners/{id}")
def edit_partner(id: int, b: PartnerIn, c: Ctx = Depends(ctx)):
    c.need_network("partners")
    p = c.s.get(Partner, id)
    if not p:
        raise HTTPException(404, "Not found")
    d, was = b.tidy(), p.status
    if d["status"] == "active" and was != "active" and not brand.current_logo(c.s, p.id):
        raise HTTPException(409, "Approve this partner's logo first. network ads have to be able to show it.")
    for k, v in d.items():
        setattr(p, k, v)
    c.audit("partner.edit", p.name, f"{was} → {p.status}" if was != p.status else "")
    c.s.flush()
    if was != p.status and "active" in (was, p.status):
        flag_affected(c, f"{p.name} {'joined' if p.status == 'active' else 'is no longer on'} the partner list")
    return row(p)


@r.get("/strip")
def strip(w: float = Query(gt=0, le=8000), h: float = Query(gt=0, le=8000), c: Ctx = Depends(ctx)):
    logos, miss = brand.strip_logos(c.s)
    return {"tiles": brand.strip_layout(w, h, logos), "missing": miss}


# --- designs ---------------------------------------------------------------------------------------
class DesignIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    width: int = Field(ge=100, le=4096)
    height: int = Field(ge=100, le=4096)
    doc: dict
    campaign_id: int | None = None
    rev: int | None = None


def dview(d):
    return row(d)


@r.get("/ws/{ws}/designs")
def designs(ws: int, c: Ctx = Depends(ctx)):
    c.need(ws, "view")
    q = select(Design).where((Design.workspace_id == ws) | (Design.workspace_id.is_(None) & Design.is_template)).order_by(Design.updated.desc())
    all_ = [row(d, "doc") for d in c.s.scalars(q)]
    net = c.s.get(Workspace, ws).kind == "network"
    return {"designs": [d for d in all_ if not d["is_template"]], "templates": [d for d in all_ if d["is_template"] and (net or d["workspace_id"])]}


@r.get("/designs/{id}")
def get_design(id: int, c: Ctx = Depends(ctx)):
    d = c.s.get(Design, id)
    if not d or (d.workspace_id and not c.caps(d.workspace_id)):
        raise HTTPException(404, "Not found")
    return dview(d)


def can_lock(c, ws):
    """Who may change locked brand elements."""
    w = c.s.get(Workspace, ws)
    return c.can(ws, "brand") if w.kind == "network" else c.can(ws, "accounts")


def check_locks(c, ws, old, new):
    if can_lock(c, ws):
        return
    now_ = {l["id"]: l for l in new["layers"]}
    for l in old["layers"]:
        if l["locked"] and now_.get(l["id"]) != l:
            raise HTTPException(403, f"“{l['name']}” is locked. Ask an administrator to change it.")
    before = {l["id"] for l in old["layers"] if l["locked"]}
    for l in new["layers"]:
        if l["locked"] and l["id"] not in before:
            l["locked"] = False


@r.post("/ws/{ws}/designs")
def new_design(ws: int, b: DesignIn, c: Ctx = Depends(ctx)):
    c.need(ws, "create")
    if b.campaign_id and getattr(c.s.get(Campaign, b.campaign_id), "workspace_id", None) != ws:
        raise HTTPException(400, "Unknown campaign")
    d = Design(workspace_id=ws, name=b.name, width=b.width, height=b.height, doc=render.clean(b.doc, b.width, b.height), campaign_id=b.campaign_id)
    c.s.add(d)
    c.s.flush()
    return dview(d)


class FromTemplate(BaseModel):
    template_id: int
    name: str = Field(min_length=1, max_length=160)
    width: int | None = Field(None, ge=100, le=4096)
    height: int | None = Field(None, ge=100, le=4096)
    campaign_id: int | None = None
    as_template: bool = False


def refit(doc, w0, h0, w, h):
    """Move a layout to a new shape. Everything keeps its proportions; positions follow the canvas."""
    if (w0, h0) == (w, h):
        return doc
    k = min(w / w0, h / h0)
    out = {"bg": doc["bg"], "layers": []}
    for l in doc["layers"]:
        n = dict(l)
        full = l["w"] >= .98 * w0 and l["h"] >= .98 * h0
        if full and l["type"] in ("rect", "image"):
            n |= {"x": 0, "y": 0, "w": w, "h": h}
        else:
            wide = l["type"] in ("strip", "text")
            n["w"] = l["w"] / w0 * w if wide else l["w"] * k
            n["h"] = l["h"] / h0 * h if l["type"] == "strip" else l["h"] * k
            n["x"] = (l["x"] + l["w"] / 2) / w0 * w - n["w"] / 2
            n["y"] = (l["y"] + l["h"] / 2) / h0 * h - n["h"] / 2
            for f in ("size", "radius", "strokeW"):
                if f in n:
                    n[f] = l[f] * k
        out["layers"].append(n)
    return out


@r.post("/ws/{ws}/designs/copy")
def copy_design(ws: int, b: FromTemplate, c: Ctx = Depends(ctx)):
    """Start from a template, or make the same design in another size."""
    c.need(ws, "create")
    t = c.s.get(Design, b.template_id)
    if not t or (t.workspace_id and t.workspace_id != ws):
        raise HTTPException(404, "Not found")
    if b.as_template and not can_lock(c, ws):
        raise HTTPException(403, "Only an administrator can save templates.")
    w, h = b.width or t.width, b.height or t.height
    d = Design(workspace_id=ws, name=b.name, width=w, height=h, category=t.category, is_template=b.as_template, campaign_id=b.campaign_id or t.campaign_id,
               doc=render.clean(refit(t.doc, t.width, t.height, w, h), w, h))
    c.s.add(d)
    c.s.flush()
    return dview(d)


@r.put("/designs/{id}")
def save_design(id: int, b: DesignIn, c: Ctx = Depends(ctx)):
    d = c.s.get(Design, id)
    if not d or not d.workspace_id:
        raise HTTPException(404 if not d else 403, "Not found" if not d else "Built-in templates can't be changed. Make a copy.")
    c.need(d.workspace_id, "create")
    if d.is_template and not can_lock(c, d.workspace_id):
        raise HTTPException(403, "Only an administrator can change templates.")
    if b.rev is not None and b.rev != d.rev:
        raise HTTPException(409, "Someone else saved this design while you had it open. Reload to see their version.")
    doc = render.clean(b.doc, b.width, b.height)
    if (b.width, b.height) != (d.width, d.height) and not can_lock(c, d.workspace_id) and any(l["locked"] for l in d.doc["layers"]):
        raise HTTPException(403, "Use “Copy to another size” for designs with locked parts.")
    check_locks(c, d.workspace_id, d.doc, doc)
    d.name, d.width, d.height, d.doc, d.rev = b.name, b.width, b.height, doc, d.rev + 1
    if "campaign_id" in b.model_fields_set:
        d.campaign_id = b.campaign_id
    c.s.flush()
    return dview(d)


@r.delete("/designs/{id}")
def del_design(id: int, c: Ctx = Depends(ctx)):
    d = c.s.get(Design, id)
    if not d or not d.workspace_id:
        raise HTTPException(404, "Not found")
    c.need(d.workspace_id, "create")
    if d.is_template and not can_lock(c, d.workspace_id):
        raise HTTPException(403, "Only an administrator can delete templates.")
    c.audit("design.delete", d.name, ws=d.workspace_id)
    c.s.delete(d)
    return {"ok": True}


@r.post("/ws/{ws}/designs/preview")
def preview(ws: int, b: DesignIn, c: Ctx = Depends(ctx)):
    """The finished picture and what the brand check sees in it, without saving anything."""
    import base64
    c.need(ws, "view")
    im, shown = render.render(c.s, render.clean(b.doc, b.width, b.height), b.width, b.height, ws)
    im.thumbnail((1400, 1400))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=88)
    return {"image": "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode(), "shown": shown}


class ExportDesign(BaseModel):
    format: str = Field("png", pattern="^(png|jpg)$")
    alt: str = Field("", max_length=1000)


@r.post("/designs/{id}/export")
def export_design(id: int, b: ExportDesign, c: Ctx = Depends(ctx)):
    d = c.s.get(Design, id)
    if not d or not d.workspace_id:
        raise HTTPException(404, "Not found")
    c.need(d.workspace_id, "create")
    im, shown = render.render(c.s, d.doc, d.width, d.height, d.workspace_id)
    p = config.TMP / f"{uuid.uuid4().hex}.{b.format}"
    try:
        im.save(p, quality=95) if b.format == "jpg" else im.save(p, optimize=False)
        m = video.store(c.s, p, d.workspace_id, f"{d.name}.{b.format}", c.user.id, origin="design", campaign_id=d.campaign_id, shown=shown | {"design": d.id, "design_rev": d.rev},
                        alt=b.alt, licence="Made in UGN Marketing")
    finally:
        p.unlink(missing_ok=True)
    c.audit("design.export", d.name, f"version {d.rev}", d.workspace_id)
    return mview(m)


# --- designing with ChatGPT or Claude ------------------------------------------------------------------
