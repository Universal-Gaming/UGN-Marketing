"""Campaigns, posts, approvals, calendar, hashtags and writing help."""
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from .. import copywriting, booked, publish, rules
from ..core import Ctx, ctx, day, notify, parse_when, row, setting
from ..db import now
from ..models import (Account, Booked, Campaign, Decision, Job, Media, Member, Partner, Post, Revision, TagGroup, User, Variant, Workspace)
from ..platforms import P, full_text, length

r = APIRouter()
EARLY = ["idea", "draft", "production"]
OPEN = ["idea", "draft", "production", "review", "changes", "approved", "scheduled", "publishing", "failed"]


# --- campaigns -------------------------------------------------------------------------------
class CampaignIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    kind: str
    objective: str = Field("", max_length=120)
    description: str = ""
    audience: str = ""
    messaging: str = ""
    start: str = ""
    end: str = ""
    platforms: list[str] = []
    targets: dict[str, float] = {}
    notes: str = ""
    status: str = "active"

    def tidy(self):
        if self.kind not in rules.KINDS:
            raise HTTPException(400, "Pick a campaign type.")
        if self.status not in ("active", "paused", "done", "archived"):
            raise HTTPException(400, "Unknown status")
        self.start, self.end = day(self.start), day(self.end)
        if self.start and self.end and self.end < self.start:
            raise HTTPException(400, "The end date is before the start date.")
        self.platforms = [p for p in self.platforms if p in P]
        return self.model_dump()


@r.get("/ws/{ws}/campaigns")
def campaigns(ws: int, c: Ctx = Depends(ctx)):
    c.need(ws, "view")
    out = []
    for x in c.s.scalars(select(Campaign).where(Campaign.workspace_id == ws).order_by(Campaign.id.desc())):
        st = list(c.s.scalars(select(Post.status).where(Post.campaign_id == x.id)))
        out.append(row(x) | {"posts": len(st), "published": st.count("published")})
    return out


@r.post("/ws/{ws}/campaigns")
def new_campaign(ws: int, b: CampaignIn, c: Ctx = Depends(ctx)):
    c.need(ws, "campaign")
    if b.kind == "official" and c.s.get(Workspace, ws).kind != "network":
        raise HTTPException(400, "Official brand campaigns live in the main workspace.")
    x = Campaign(workspace_id=ws, **b.tidy())
    c.s.add(x)
    c.s.flush()
    c.audit("campaign.create", x.name, ws=ws)
    return row(x)


@r.put("/campaigns/{id}")
def edit_campaign(id: int, b: CampaignIn, c: Ctx = Depends(ctx)):
    x = c.fetch(Campaign, id, "campaign")
    kind = x.kind
    for k, v in b.tidy().items():
        setattr(x, k, v)
    if kind != x.kind:  # different rules now apply, so approvals no longer count
        for p in c.s.scalars(select(Post).where(Post.campaign_id == x.id, Post.status.in_(("approved", "scheduled", "review")))):
            reopen(c, p, "The campaign type changed")
    c.audit("campaign.edit", x.name, ws=x.workspace_id)
    return row(x)


# --- posts -----------------------------------------------------------------------------------
class VariantIn(BaseModel):
    platform: str
    account_id: int | None = None
    title: str = Field("", max_length=200)
    caption: str = Field("", max_length=30000)
    hashtags: str = Field("", max_length=1000)
    media: list[int] | None = None


class PostIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    campaign_id: int | None = None
    partner_id: int | None = None
    kind: str = ""
    content_type: str = Field("post", max_length=40)
    body: str = Field("", max_length=30000)
    link: str = Field("", max_length=600)
    media: list[int] = Field([], max_length=10)
    deadline: str = ""
    notes: str = Field("", max_length=10000)
    assignee_id: int | None = None
    scheduled_at: str | None = None
    status: str | None = None
    variants: list[VariantIn] = []
    rev: int | None = None  # what the editor last saw, so two people don't overwrite each other


MATERIAL = ("title", "campaign_id", "kind", "body", "link", "media")


def snapshot(c, p):
    vs = c.s.scalars(select(Variant).where(Variant.post_id == p.id).order_by(Variant.id)).all()
    return {k: getattr(p, k) for k in MATERIAL} | {"variants": [{k: getattr(v, k) for k in ("platform", "account_id", "title", "caption", "hashtags", "media")} for v in vs]}


def view(c, p, full=False):
    vs = c.s.scalars(select(Variant).where(Variant.post_id == p.id).order_by(Variant.id)).all()
    d = row(p) | {"variants": [row(v) | {"label": P[v.platform]["label"]} for v in vs]}
    d["effective_kind"] = rules.post_kind(c.s, p)
    if p.media:
        m = c.s.get(Media, p.media[0])
        d["thumb"] = m.id if m and m.preview else None
    if full:
        who = {u.id: u.name for u in c.s.scalars(select(User))}
        d["history"] = [row(x) | {"who": who.get(x.user_id, "Someone")} for x in c.s.scalars(select(Decision).where(Decision.post_id == p.id).order_by(Decision.id.desc()))]
        d["revisions"] = [row(x) | {"who": who.get(x.user_id, "Someone")} for x in c.s.scalars(select(Revision).where(Revision.post_id == p.id).order_by(Revision.id.desc()).limit(20))]
        d["creator"] = who.get(p.created_by)
        d["checks"] = rules.check(c.s, p)
        d["caps"] = sorted(c.caps(p.workspace_id))
        d["can_approve"] = can_approve(c, p)[0]
        d["why_not"] = can_approve(c, p)[1]
        for v in d["variants"]:
            t = full_text(v["platform"], v["caption"], v["hashtags"], p.link)
            v |= {"text": t, "length": length(v["platform"], t), "limit": P[v["platform"]]["limit"], "open": P[v["platform"]]["open"]}
            a = c.s.get(Account, v["account_id"]) if v["account_id"] else None
            v["auto"] = bool(a and a.provider != "manual" and a.status != "revoked")
            v["account"] = a.name if a else ""
    return d


def apply(c, p, b, ws):
    """Write the form onto the post. Returns whether anything people will see changed."""
    for mid in {*b.media, *[m for v in b.variants for m in v.media or []]}:
        m = c.s.get(Media, mid)
        if not m or m.workspace_id != ws or m.kind not in ("image", "video"):
            raise HTTPException(400, "Attach pictures and videos from this workspace's library.")
    if b.campaign_id and getattr(c.s.get(Campaign, b.campaign_id), "workspace_id", None) != ws:
        raise HTTPException(400, "That campaign is in another workspace.")
    if b.kind and b.kind not in rules.KINDS:
        raise HTTPException(400, "Unknown post type")
    if b.assignee_id:
        u = c.s.get(User, b.assignee_id)
        if not u or not (u.is_super or c.s.scalar(select(Member.id).where(Member.user_id == u.id, Member.workspace_id == ws))):
            raise HTTPException(400, "That person isn't in this workspace.")
    if b.partner_id and not c.s.get(Partner, b.partner_id):
        raise HTTPException(400, "Unknown partner")
    before = snapshot(c, p) if p.id else None
    for k in ("title", "campaign_id", "partner_id", "kind", "content_type", "body", "link", "media", "notes", "assignee_id"):
        setattr(p, k, getattr(b, k))
    p.deadline = day(b.deadline)
    if not p.id:
        c.s.add(p)
    c.s.flush()
    have = {v.platform: v for v in c.s.scalars(select(Variant).where(Variant.post_id == p.id))}
    want = {}
    for v in b.variants:
        if v.platform not in P or v.platform in want:
            raise HTTPException(400, "Each platform can be used once per post.")
        if v.account_id:
            a = c.s.get(Account, v.account_id)
            if not a or a.workspace_id != ws or a.platform != v.platform:
                raise HTTPException(400, f"That {P[v.platform]['label']} account belongs to another workspace.")
        want[v.platform] = v
    for k, old in have.items():
        if k not in want:
            if old.status in ("published", "publishing", "unknown"):
                raise HTTPException(409, f"{P[k]['label']} has already been sent, so it can't be removed.")
            c.s.delete(old)
    for k, v in want.items():
        x = have.get(k)
        if x and x.status in ("published", "publishing", "unknown"):
            if any(getattr(x, f) != getattr(v, f) for f in ("caption", "title", "hashtags")):
                raise HTTPException(409, f"{P[k]['label']} has already been sent, so its text is locked. Duplicate the post to change it.")
            continue
        if not x:
            x = Variant(post_id=p.id, platform=k)
            c.s.add(x)
        x.account_id, x.title, x.caption, x.hashtags, x.media = v.account_id, v.title, v.caption, v.hashtags, v.media
    c.s.flush()
    return before is None or before != snapshot(c, p)


def reopen(c, p, why):
    publish.unqueue(c.s, p)
    p.approved_rev = p.facts_rev = None
    p.status = "draft"
    c.s.add(Decision(post_id=p.id, rev=p.rev, user_id=c.user.id, kind="reopened", note=why))
    c.audit("post.approval_removed", p.title, why, p.workspace_id)


@r.get("/ws/{ws}/posts")
def posts(ws: int, start: str = "", end: str = "", status: str = "", campaign: int = 0, platform: str = "", q: str = "", c: Ctx = Depends(ctx)):
    c.need(ws, "view")
    x = select(Post).where(Post.workspace_id == ws)
    if start:
        x = x.where(Post.scheduled_at >= parse_when(start))
    if end:
        x = x.where(Post.scheduled_at < parse_when(end))
    if status == "unscheduled":
        x = x.where(Post.scheduled_at.is_(None), Post.status.in_(OPEN))
    elif status:
        x = x.where(Post.status.in_(status.split(",")))
    if campaign:
        x = x.where(Post.campaign_id == campaign)
    if platform:
        x = x.where(Post.id.in_(select(Variant.post_id).where(Variant.platform == platform)))
    if q:
        x = x.where(Post.title.icontains(q, autoescape=True) | Post.body.icontains(q, autoescape=True))
    return [view(c, p) for p in c.s.scalars(x.order_by(Post.scheduled_at.is_(None), Post.scheduled_at.desc(), Post.id.desc()).limit(500))]


@r.post("/ws/{ws}/posts")
def new_post(ws: int, b: PostIn, c: Ctx = Depends(ctx)):
    c.need(ws, "create")
    p = Post(workspace_id=ws, created_by=c.user.id, status=b.status if b.status in EARLY else "draft")
    apply(c, p, b, ws)
    p.scheduled_at = parse_when(b.scheduled_at)
    c.s.add(Revision(post_id=p.id, rev=1, user_id=c.user.id, snapshot=snapshot(c, p)))
    c.audit("post.create", p.title, ws=ws)
    c.s.flush()
    return view(c, p, True)


@r.get("/posts/{id}")
def get_post(id: int, c: Ctx = Depends(ctx)):
    return view(c, c.fetch(Post, id), True)


@r.put("/posts/{id}")
def edit_post(id: int, b: PostIn, c: Ctx = Depends(ctx)):
    p = c.fetch(Post, id, "create")
    if b.rev is not None and b.rev != p.rev:
        raise HTTPException(409, "Someone else changed this post while you had it open. Reload to see their version.")
    if p.status in ("published", "cancelled"):
        raise HTTPException(409, "This post is finished. Duplicate it to use it again.")
    when = parse_when(b.scheduled_at)
    changed = apply(c, p, b, p.workspace_id)
    if when != p.scheduled_at:
        if p.status in ("scheduled", "publishing"):
            c.need(p.workspace_id, "publish")
            retime(c, p, when)
        else:
            p.scheduled_at = when
    if changed:
        p.rev += 1
        c.s.add(Revision(post_id=p.id, rev=p.rev, user_id=c.user.id, snapshot=snapshot(c, p)))
        c.audit("post.edit", p.title, f"version {p.rev}", p.workspace_id)
        if p.status in ("approved", "scheduled", "publishing", "review", "failed"):
            reopen(c, p, "The post was edited, so it needs approval again")
    if b.status in EARLY and p.status in [*EARLY, "changes"]:
        p.status = b.status
    c.s.flush()
    return view(c, p, True)


def retime(c, p, when):
    if not when:
        raise HTTPException(400, "Unschedule the post first if it shouldn't have a time.")
    if when < now():
        raise HTTPException(400, "That time has already passed.")
    for v in c.s.scalars(select(Variant).where(Variant.post_id == p.id, Variant.status == "queued")):
        for j in c.s.scalars(select(Job).where(Job.key == f"variant:{v.id}", Job.status == "queued")):
            j.run_at = when
    p.scheduled_at = when


class When(BaseModel):
    scheduled_at: str | None


@r.post("/posts/{id}/move")
def move(id: int, b: When, c: Ctx = Depends(ctx)):
    """Calendar drag and drop."""
    p = c.fetch(Post, id)
    when = parse_when(b.scheduled_at)
    if p.status in ("published", "publishing", "cancelled"):
        raise HTTPException(409, "This post has already gone out.")
    if p.status == "scheduled":
        c.need(p.workspace_id, "publish")
        retime(c, p, when)
    else:
        c.need(p.workspace_id, "create")
        p.scheduled_at = when
    c.audit("post.move", p.title, b.scheduled_at or "no date", p.workspace_id)
    return view(c, p)


@r.post("/posts/{id}/duplicate")
def duplicate(id: int, c: Ctx = Depends(ctx)):
    p = c.fetch(Post, id, "create")
    n = Post(workspace_id=p.workspace_id, created_by=c.user.id, status="draft", title=f"{p.title} (copy)"[:200],
             **{k: getattr(p, k) for k in ("campaign_id", "partner_id", "kind", "content_type", "body", "link", "media", "notes")})
    c.s.add(n)
    c.s.flush()
    for v in c.s.scalars(select(Variant).where(Variant.post_id == p.id)):
        c.s.add(Variant(post_id=n.id, **{k: getattr(v, k) for k in ("platform", "account_id", "title", "caption", "hashtags", "media")}))
    c.s.flush()
    c.s.add(Revision(post_id=n.id, rev=1, user_id=c.user.id, snapshot=snapshot(c, n)))
    c.audit("post.duplicate", p.title, ws=p.workspace_id)
    return view(c, n)


def can_approve(c, p):
    kind = rules.post_kind(c.s, p)
    caps = c.caps(p.workspace_id)
    if kind in ("official", "joint", "recruitment"):
        net = c.network()
        if "network_review" not in c.caps(net.id):
            return False, "Posts of this type need an workspace administrator to approve them."
    elif "review" not in caps:
        return False, "Your role can't approve posts."
    if p.created_by == c.user.id and not setting(c.s, "allow_self_approval"):
        return False, "Someone other than the author has to approve this."
    return True, ""


class Act(BaseModel):
    action: str
    note: str = Field("", max_length=4000)
    facts: bool = False
    scheduled_at: str | None = None


@r.post("/posts/{id}/act")
def act(id: int, b: Act, c: Ctx = Depends(ctx)):
    p = c.fetch(Post, id)
    ws, s, a = p.workspace_id, c.s, b.action
    note = b.note.strip()

    def log(kind, checks=None):
        s.add(Decision(post_id=p.id, rev=p.rev, user_id=c.user.id, kind=kind, note=note, checks=checks))
        c.audit(f"post.{kind}", p.title, note, ws)

    if a == "comment":
        if not (c.can(ws, "create") or c.can(ws, "review")):
            raise HTTPException(403, "Your role can't comment.")
        if not note:
            raise HTTPException(400, "Write a comment first.")
        log("comment")
        notify(s, ws, "review", "comment", f"{c.user.name} commented on {p.title}: {note[:120]}", f"/posts/{p.id}", [p.created_by])
    elif a == "submit":
        c.need(ws, "create")
        if p.status not in [*EARLY, "changes"]:
            raise HTTPException(409, "This post has already been sent for review.")
        bad = [x for x in rules.check(s, p) if x["level"] == "fail"]
        if bad:
            raise HTTPException(409, "Fix these first: " + "; ".join(x["label"] for x in bad) + ".")
        p.status = "review"
        log("submitted")
        notify(s, ws, "review", "approval", f"Waiting for approval: {p.title}", f"/posts/{p.id}")
    elif a == "approve":
        ok, why = can_approve(c, p)
        if not ok:
            raise HTTPException(403, why)
        if p.status != "review":
            raise HTTPException(409, "Send it for review first.")
        if b.facts:
            p.facts_rev = p.rev
        checks = rules.check(s, p)
        bad = rules.blocks(checks)
        p.compliance = checks
        if bad:
            raise HTTPException(409, "It can't be approved yet: " + "; ".join(x["label"] for x in bad) + ".")
        p.status, p.approved_rev = "approved", p.rev
        log("approved", checks)
        notify(s, ws, "publish", "approved", f"Approved: {p.title}", f"/posts/{p.id}", [p.created_by])
    elif a in ("changes", "reject"):
        if not can_approve(c, p)[0] and not c.can(ws, "review"):
            raise HTTPException(403, "Your role can't review posts.")
        if p.status not in ("review", "approved", "scheduled"):
            raise HTTPException(409, "This post isn't waiting for review.")
        if not note:
            raise HTTPException(400, "Say what needs to change.")
        publish.unqueue(s, p)
        p.approved_rev = None
        p.status = "changes" if a == "changes" else "cancelled"
        log("changes" if a == "changes" else "rejected")
        notify(s, ws, "review", "approval", f"{'Changes asked for' if a == 'changes' else 'Rejected'}: {p.title}. {note[:160]}", f"/posts/{p.id}", [p.created_by])
    elif a == "schedule":
        c.need(ws, "publish")
        if p.status not in ("approved", "failed") or p.approved_rev != p.rev:
            raise HTTPException(409, "It needs approval before it can be scheduled.")
        when = parse_when(b.scheduled_at) or p.scheduled_at
        if not when:
            raise HTTPException(400, "Pick a date and time.")
        if when < now() - timedelta(minutes=2):
            raise HTTPException(400, "That time has already passed.")
        bad = rules.blocks(rules.check(s, p))
        if bad:
            raise HTTPException(409, "The brand check stopped this: " + "; ".join(x["label"] for x in bad) + ".")
        p.scheduled_at, p.status = when, "scheduled"
        publish.enqueue(s, p)
        publish.rollup(s, p)
        log("scheduled")
    elif a == "unschedule":
        c.need(ws, "publish")
        if p.status not in ("scheduled", "publishing", "failed"):
            raise HTTPException(409, "This post isn't scheduled.")
        publish.unqueue(s, p)
        p.status = "approved" if p.approved_rev == p.rev else "draft"
        s.flush()
        if any(v.status in ("published", "publishing", "unknown") for v in s.scalars(select(Variant).where(Variant.post_id == p.id))):
            for v in s.scalars(select(Variant).where(Variant.post_id == p.id, Variant.status == "draft")):
                v.status = "cancelled"
            publish.rollup(s, p)
        log("unscheduled")
    elif a == "cancel":
        c.need(ws, "create")
        if p.status in ("published", "publishing"):
            raise HTTPException(409, "It has already gone out.")
        publish.unqueue(s, p, "cancelled")
        p.status = "cancelled"
        log("cancelled")
    else:
        raise HTTPException(400, "Unknown action")
    s.flush()
    return view(c, p, True)


class Done(BaseModel):
    result: str  # published | not_published | retry
    url: str = Field("", max_length=600)
    published_at: str | None = None
    notes: str = Field("", max_length=4000)


@r.post("/variants/{id}/record")
def record(id: int, b: Done, c: Ctx = Depends(ctx)):
    """A person says what happened: they posted by hand, or they checked an uncertain post."""
    v = c.s.get(Variant, id)
    if not v:
        raise HTTPException(404, "Not found")
    p = c.fetch(Post, v.post_id, "publish")
    if b.url and not b.url.startswith(("https://", "http://")):
        raise HTTPException(400, "Paste the full address, starting with https://")
    if v.status not in ("ready", "unknown", "missed", "failed"):
        raise HTTPException(409, "There is nothing to record for this platform yet.")
    v.notes = b.notes
    if b.result == "published":
        if p.approved_rev != p.rev:
            raise HTTPException(409, "This version was never approved.")
        when = parse_when(b.published_at) or now()
        if when > now() + timedelta(minutes=5):
            raise HTTPException(400, "The posting time can't be in the future.")
        publish.finish(c.s, v, p, "auto" if v.status == "unknown" else "manual", url=b.url, when=when)
    elif b.result in ("not_published", "retry"):
        v.status, v.error, v.remote_id = "failed", "Checked by a person: it was not posted.", ""
        if b.result == "retry":
            if p.approved_rev != p.rev:
                raise HTTPException(409, "It needs approval first.")
            v.status, v.error = "queued", ""
            c.s.add(Job(queue="publish", workspace_id=p.workspace_id, key=f"variant:{v.id}", run_at=now(), label=f"{P[v.platform]['label']}: {p.title}", payload={"variant_id": v.id, "rev": p.rev}))
        publish.rollup(c.s, p)
    else:
        raise HTTPException(400, "Unknown result")
    c.audit("post.recorded", f"{P[v.platform]['label']}: {p.title}", f"{b.result} {b.url}", p.workspace_id)
    c.s.flush()
    return view(c, p, True)


# --- writing help ------------------------------------------------------------------------------
class Adapt(BaseModel):
    platforms: list[str]
    body: str = Field("", max_length=30000)
    title: str = Field("", max_length=200)
    link: str = Field("", max_length=600)
    tags: str = Field("", max_length=1000)


@r.post("/ws/{ws}/adapt")
def adapt(ws: int, b: Adapt, c: Ctx = Depends(ctx)):
    c.need(ws, "create")
    v = c.s.get(Workspace, ws).voice or {}
    return {p: copywriting.adapt(p, b.body, b.title, b.link, b.tags, v) for p in b.platforms if p in P}


class Tags(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    tags: str = Field(max_length=1000)


@r.get("/ws/{ws}/tags")
def tags(ws: int, c: Ctx = Depends(ctx)):
    c.need(ws, "view")
    return [row(t) for t in c.s.scalars(select(TagGroup).where(TagGroup.workspace_id == ws).order_by(TagGroup.name))]


@r.post("/ws/{ws}/tags")
def add_tags(ws: int, b: Tags, c: Ctx = Depends(ctx)):
    c.need(ws, "create")
    import re
    t = list(dict.fromkeys("#" + x.lstrip("#") for x in re.split(r"[\s,]+", b.tags) if re.fullmatch(r"#?\w+", x)))
    if not t:
        raise HTTPException(400, "Add at least one hashtag. They can only use letters, numbers and underscores.")
    g = TagGroup(workspace_id=ws, name=b.name, tags=" ".join(t))
    c.s.add(g)
    c.s.flush()
    return row(g)


@r.delete("/tags/{id}")
def del_tags(id: int, c: Ctx = Depends(ctx)):
    c.s.delete(c.fetch(TagGroup, id, "create"))
    return {"ok": True}


# --- 30-day plan --------------------------------------------------------------------------------
THEMES = {
    "education": ("Teach something", "How-to or explainer for your audience", "education"), "faq": ("Answer a question", "One question your audience really asks, with a short answer", "faq"),
    "video": ("Short video", "Vertical video, 15 to 60 seconds", "video"), "community": ("Ask the community", "A question people enjoy answering", "community"),
    "spotlight": ("Partner spotlight", "Remember: name every partner, or only the main brand", "spotlight"), "recruit": ("Invite new members", "Tell people how to join", "recruitment"),
    "news": ("Network news", "Something that really happened this week", "announcement"), "howto": ("How to connect", "Explain how to get started", "tutorial"),
}


class Plan(BaseModel):
    start: str
    days: int = Field(30, ge=7, le=62)
    per_week: int = Field(4, ge=1, le=14)
    hour: int = Field(12, ge=0, le=23)
    themes: list[str]
    campaign_id: int | None = None
    kind: str = ""
    platforms: list[str] = []
    create: bool = False


@r.post("/ws/{ws}/plan")
def plan(ws: int, b: Plan, c: Ctx = Depends(ctx)):
    """Spreads the chosen themes evenly over the days, skipping days that already have a post."""
    from zoneinfo import ZoneInfo
    c.need(ws, "campaign")
    tz = ZoneInfo(c.user.tz)
    themes = [t for t in b.themes if t in THEMES]
    if not themes:
        raise HTTPException(400, "Pick at least one theme.")
    if b.campaign_id and getattr(c.s.get(Campaign, b.campaign_id), "workspace_id", None) != ws:
        raise HTTPException(400, "Unknown campaign")
    d0 = datetime.strptime(day(b.start) or datetime.now(tz).strftime("%Y-%m-%d"), "%Y-%m-%d")
    busy = {p.astimezone(tz).date() for p in c.s.scalars(select(Post.scheduled_at).where(Post.workspace_id == ws, Post.scheduled_at.is_not(None), Post.status != "cancelled"))}
    busy |= {x.astimezone(tz).date() for x in c.s.scalars(select(Booked.at).where(Booked.workspace_id == ws))}
    n = max(1, round(b.per_week * b.days / 7))
    items, used, k = [], {}, 0
    for i in range(n):
        d = d0 + timedelta(days=int(i * b.days / n))
        while b.per_week <= 7 and d.date() in busy and d < d0 + timedelta(days=b.days - 1):
            d += timedelta(days=1)
        if b.per_week <= 7 and d.date() in busy:
            continue
        slot = used.get(d.date(), 0)
        used[d.date()] = slot + 1
        busy.add(d.date())
        t = THEMES[themes[k % len(themes)]]
        k += 1
        when = d.replace(hour=min(23, b.hour + 4 * slot), tzinfo=tz)
        if when > now():
            items.append({"title": t[0], "note": t[1], "type": t[2], "when": when.isoformat()})
    if b.create:
        for x in items:
            p = Post(workspace_id=ws, created_by=c.user.id, status="idea", title=x["title"], notes=x["note"], content_type=x["type"], kind=b.kind if b.kind in rules.KINDS else "",
                     campaign_id=b.campaign_id, scheduled_at=parse_when(x["when"]))
            c.s.add(p)
            c.s.flush()
            for pl in b.platforms:
                if pl in P:
                    c.s.add(Variant(post_id=p.id, platform=pl))
        c.audit("plan.create", f"{len(items)} ideas", ws=ws)
    return {"items": items, "created": b.create}


# --- posts already booked in Buffer or Metricool -----------------------------------------------------
@r.get("/ws/{ws}/booked")
def booked_posts(ws: int, start: str, end: str, platform: str = "", c: Ctx = Depends(ctx)):
    c.need(ws, "view")
    q = select(Booked).where(Booked.workspace_id == ws, Booked.at >= parse_when(start), Booked.at < parse_when(end))
    if platform:
        q = q.where(Booked.platform == platform)
    st = booked.state(c.s, ws)
    return {"items": booked.grouped(c.s.scalars(q.order_by(Booked.at, Booked.id))), "file": st.get("file"), "checked": st.get("checked"), "error": st.get("error", ""), "live": st.get("platforms", [])}


@r.post("/ws/{ws}/booked/refresh")
def booked_refresh(ws: int, c: Ctx = Depends(ctx)):
    c.need(ws, "create")
    c.s.commit()  # don't hold the database while Buffer answers
    n = booked.sync(ws)
    if n is None:
        raise HTTPException(409, "Connect Buffer under Admin, Social accounts first. Then this reads your Buffer queue by itself.")
    return {"found": n}


@r.post("/ws/{ws}/booked/import")
def booked_import(ws: int, b: dict, c: Ctx = Depends(ctx)):
    c.need(ws, "create")
    n = booked.load_file(c.s, ws, b)
    c.audit("booked.import", f"{n} posts", ws=ws)
    return {"added": n}


@r.get("/meta")
def meta(c: Ctx = Depends(ctx)):
    return {"platforms": P, "kinds": rules.KINDS, "themes": {k: v[0] for k, v in THEMES.items()}}


@r.get("/ws/{ws}/team")
def team(ws: int, c: Ctx = Depends(ctx)):
    c.need(ws, "view")
    q = select(User).where(User.active, User.is_super | User.id.in_(select(Member.user_id).where(Member.workspace_id == ws))).order_by(User.name)
    return [{"id": u.id, "name": u.name} for u in c.s.scalars(q)]
