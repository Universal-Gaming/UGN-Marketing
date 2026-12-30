"""Tracked links, numbers, reports, knowledge and administration."""
import csv
import io
import re
import secrets
import shutil
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.dialects.sqlite import insert

from .. import __version__, backup, booked, brand, config, publish, render, rules, security, worker
from ..core import DEFAULTS, ROLES, Ctx, audit, ctx, day, db, put_setting, row, setting, slugify
from ..db import now
from ..models import (Account, Audit, Booked, Campaign, Clicks, Decision, Job, Knowledge, Link, Login, Media, Member, Metric, Partner, Post, Setting, User, Variant, Workspace)
from ..platforms import P

r = APIRouter()
public = APIRouter()
BOT = re.compile(r"bot|crawl|spider|preview|facebookexternalhit|slurp|curl|wget|python|headless|monitor|scan", re.I)


# --- links ---------------------------------------------------------------------------------------
class LinkIn(BaseModel):
    dest: str = Field(min_length=4, max_length=600)
    label: str = Field("", max_length=160)
    slug: str = Field("", max_length=50)
    campaign_id: int | None = None
    partner_id: int | None = None
    post_id: int | None = None
    platform: str = ""
    medium: str = Field("social", max_length=60)
    content: str = Field("", max_length=100)
    term: str = Field("", max_length=100)


def lview(s, k):
    n, b = s.execute(select(func.coalesce(func.sum(Clicks.count), 0), func.coalesce(func.sum(Clicks.bots), 0)).where(Clicks.link_id == k.id)).one()
    return row(k) | {"clicks": n, "bots": b, "url": f"{config.PUBLIC_URL}/r/{k.slug}" if config.PUBLIC_URL else "", "share": render.link_url(k)}


@r.get("/ws/{ws}/links")
def links(ws: int, c: Ctx = Depends(ctx)):
    c.need(ws, "view")
    return [lview(c.s, k) for k in c.s.scalars(select(Link).where(Link.workspace_id == ws).order_by(Link.id.desc()))]


@r.post("/ws/{ws}/links")
def new_link(ws: int, b: LinkIn, c: Ctx = Depends(ctx)):
    c.need(ws, "create")
    u = b.dest if "://" in b.dest else "https://" + b.dest
    if why := rules.approved_url(c.s, u):
        raise HTTPException(400, why + " An administrator can approve websites under Admin.")
    camp = c.s.get(Campaign, b.campaign_id) if b.campaign_id else None
    if camp and camp.workspace_id != ws:
        raise HTTPException(400, "Unknown campaign")
    if b.post_id and getattr(c.s.get(Post, b.post_id), "workspace_id", None) != ws:
        raise HTTPException(400, "Unknown post")
    if b.platform and b.platform not in P:
        raise HTTPException(400, "Unknown platform")
    kind = "discord" if rules.invite(u) else "website"
    if kind == "website":  # Discord ignores these, so invites stay clean
        p = urlsplit(u)
        q = dict(parse_qsl(p.query))
        q |= {k: v for k, v in {"utm_source": b.platform or "fbnc", "utm_medium": slugify(b.medium), "utm_campaign": slugify(camp.name) if camp else "",
                                "utm_content": slugify(b.content) if b.content else "", "utm_term": slugify(b.term) if b.term else ""}.items() if v}
        u = urlunsplit((p.scheme, p.netloc, p.path or "/", urlencode(q), p.fragment))
    slug = slugify(b.slug) if b.slug else secrets.token_urlsafe(5).replace("_", "a").replace("-", "b").lower()
    if c.s.scalar(select(Link.id).where(Link.slug == slug)):
        raise HTTPException(409, "That short name is taken.")
    k = Link(workspace_id=ws, slug=slug, dest=u, kind=kind, label=b.label or (camp.name if camp else urlsplit(u).hostname), campaign_id=b.campaign_id, partner_id=b.partner_id, post_id=b.post_id, platform=b.platform)
    c.s.add(k)
    c.s.flush()
    c.audit("link.create", k.slug, k.dest, ws)
    return lview(c.s, k)


class LinkEdit(BaseModel):
    active: bool


@r.patch("/links/{id}")
def edit_link(id: int, b: LinkEdit, c: Ctx = Depends(ctx)):
    k = c.fetch(Link, id, "create")
    k.active = b.active
    c.audit("link.active", k.slug, b.active, k.workspace_id)
    return lview(c.s, k)


@r.get("/links/{id}/qr.{fmt}")
def qr(id: int, fmt: str, size: int = Query(800, ge=120, le=3000), fg: str = Query("#000000", pattern="^#[0-9a-fA-F]{6}$"), bg: str = Query("#ffffff", pattern="^#[0-9a-fA-F]{6}$"),
       logo: bool = False, c: Ctx = Depends(ctx)):
    k = c.fetch(Link, id)
    lum = lambda h: sum(w * (v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4) for w, v in zip((.2126, .7152, .0722), (int(h[i:i + 2], 16) / 255 for i in (1, 3, 5))))  # noqa: E731
    if (lum(bg) + .05) / (lum(fg) + .05) < 4:
        raise HTTPException(400, "Phones may not be able to scan those colours. Use a dark colour on a light background.")
    url = render.link_url(k)
    if fmt == "svg":
        import segno
        buf = io.BytesIO()
        segno.make(url, error="h" if logo else "m", micro=False).save(buf, kind="svg", border=4, scale=10, dark=fg, light=bg)
        return Response(buf.getvalue(), media_type="image/svg+xml", headers={"Content-Disposition": f'attachment; filename="{k.slug}.svg"', "Content-Security-Policy": "default-src 'none'; sandbox"})
    if fmt != "png":
        raise HTTPException(404, "Not found")
    lg = None
    if logo:
        a = c.s.scalar(select(render.Asset).where(render.Asset.kind == "mascot", render.Asset.status == "approved", render.Asset.partner_id.is_(None)))
        lg = render.open_asset(a) if a else None
    im = render.qr_image(url, size, fg, bg, logo=lg)
    buf = io.BytesIO()
    im.convert("RGB").save(buf, "PNG")
    return Response(buf.getvalue(), media_type="image/png", headers={"Content-Disposition": f'inline; filename="{k.slug}.png"'})


@public.get("/r/{slug}")
@public.head("/r/{slug}")
def go(slug: str, req: Request, s=Depends(db)):
    """The public redirect. Only sends people to addresses saved here, and counts the click without recording who it was."""
    k = s.scalar(select(Link).where(Link.slug == slug[:60]))
    if not k or not k.active or rules.approved_url(s, k.dest):
        return HTMLResponse("<!doctype html><meta name=viewport content='width=device-width'><title>Link not found</title><p style='font:18px system-ui;margin:3rem'>This link isn't in use any more.", 404)
    if req.method == "GET":
        w = s.get(Workspace, k.workspace_id)
        bot = bool(BOT.search(req.headers.get("user-agent", "bot"))) or req.headers.get("purpose") == "prefetch"
        d = datetime.now(ZoneInfo("Australia/Sydney")).strftime("%Y-%m-%d") if w else ""
        q = insert(Clicks).values(link_id=k.id, day=d, count=0 if bot else 1, bots=1 if bot else 0)
        s.execute(q.on_conflict_do_update(index_elements=["link_id", "day"], set_={"count": Clicks.count + (0 if bot else 1), "bots": Clicks.bots + (1 if bot else 0)}))
    return RedirectResponse(k.dest, 302, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer-when-downgrade"})


# --- numbers ---------------------------------------------------------------------------------------
METRICS = {"followers": "Followers", "impressions": "Impressions", "reach": "Reach", "views": "Views", "watch_minutes": "Watch time (minutes)", "likes": "Likes", "comments": "Comments",
           "shares": "Shares", "saves": "Saves", "link_clicks": "Link clicks", "discord_joins": "Discord joins"}


class MetricIn(BaseModel):
    variant_id: int | None = None
    account_id: int | None = None
    values: dict[str, float]
    day: str = ""


@r.post("/ws/{ws}/metrics")
def add_metrics(ws: int, b: MetricIn, c: Ctx = Depends(ctx)):
    c.need(ws, "analytics")
    if b.variant_id:
        v = c.s.get(Variant, b.variant_id)
        p = c.s.get(Post, v.post_id) if v else None
        if not p or p.workspace_id != ws:
            raise HTTPException(404, "Not found")
        if v.status != "published":
            raise HTTPException(409, "Add numbers once the post is published.")
    elif b.account_id:
        if getattr(c.s.get(Account, b.account_id), "workspace_id", None) != ws:
            raise HTTPException(404, "Not found")
    else:
        raise HTTPException(400, "Say which post or account the numbers are for.")
    d = day(b.day) or datetime.now(ZoneInfo(c.user.tz)).strftime("%Y-%m-%d")
    save_metrics(c.s, ws, b.values, d, "manual", b.variant_id, b.account_id)
    c.audit("metrics.add", f"{'post' if b.variant_id else 'account'} {b.variant_id or b.account_id}", str(b.values), ws)
    return {"ok": True}


def save_metrics(s, ws, values, d, source, variant_id=None, account_id=None):
    for k, val in values.items():
        if k not in METRICS or not (0 <= val < 1e13):
            continue
        m = s.scalar(select(Metric).where(Metric.name == k, Metric.day == d, Metric.variant_id == variant_id if variant_id else Metric.variant_id.is_(None),
                                          Metric.account_id == account_id if account_id else Metric.account_id.is_(None)))
        if m:
            m.value, m.source, m.at = val, source, now()
        else:
            s.add(Metric(workspace_id=ws, variant_id=variant_id, account_id=account_id, name=k, value=val, day=d, source=source))


BUFFER_NAMES = {"likes": "likes", "reactions": "likes", "comments": "comments", "replies": "comments", "shares": "shares", "reposts": "shares", "retweets": "shares", "saves": "saves", "reach": "reach",
                "impressions": "impressions", "views": "views", "plays": "views", "clicks": "link_clicks", "url_clicks": "link_clicks"}


@r.post("/ws/{ws}/metrics/refresh")
def refresh(ws: int, c: Ctx = Depends(ctx)):
    """Pull the latest numbers for posts sent through Buffer. Everything else is typed in by hand."""
    c.need(ws, "analytics")
    todo = c.s.execute(select(Variant.id, Variant.remote_id, Account.secret).join(Account, Account.id == Variant.account_id).join(Post, Post.id == Variant.post_id)
                       .where(Post.workspace_id == ws, Account.provider == "buffer", Account.status != "revoked", Variant.status == "published", Variant.remote_id != "", Variant.published_at > now() - timedelta(days=90)).limit(60)).all()
    c.s.commit()
    n = 0
    try:
        for vid, rid, sec in todo:
            got = publish.buffer_metrics(security.decrypt(sec), rid)
            vals = {}
            for k, v in got.items():
                if k.lower() in BUFFER_NAMES:
                    vals[BUFFER_NAMES[k.lower()]] = float(v)
            if vals:
                save_metrics(c.s, ws, vals, datetime.now(ZoneInfo(c.user.tz)).strftime("%Y-%m-%d"), "buffer", variant_id=vid)
                n += 1
    except (publish.Refused, publish.Retry, publish.Unknown, ValueError) as e:
        raise HTTPException(502, str(e))
    return {"updated": n, "looked": len(todo)}


def span(start, end, tz):
    e = day(end) or datetime.now(tz).strftime("%Y-%m-%d")
    st = day(start) or (date.fromisoformat(e) - timedelta(days=29)).isoformat()
    if st > e:
        raise HTTPException(400, "The start date is after the end date.")
    a = datetime.fromisoformat(st).replace(tzinfo=tz)
    b = datetime.fromisoformat(e).replace(tzinfo=tz) + timedelta(days=1)
    return st, e, a, b


def facts(s, ws, st, e, a, b, campaign=0, platform=""):
    """Everything a report is built from. Counts come only from what is recorded."""
    vq = select(Variant, Post).join(Post, Post.id == Variant.post_id).where(Post.workspace_id == ws, Variant.status == "published", Variant.published_at >= a, Variant.published_at < b)
    lq = select(Link).where(Link.workspace_id == ws)
    if campaign:
        vq, lq = vq.where(Post.campaign_id == campaign), lq.where(Link.campaign_id == campaign)
    if platform:
        vq, lq = vq.where(Variant.platform == platform), lq.where(Link.platform == platform)
    pubs = s.execute(vq.order_by(Variant.published_at.desc())).all()
    latest = {}
    ids = [v.id for v, _ in pubs]
    for m in s.scalars(select(Metric).where(Metric.variant_id.in_(ids)).order_by(Metric.day)) if ids else []:
        latest.setdefault(m.variant_id, {})[m.name] = {"value": m.value, "day": m.day, "source": m.source}
    posts = [{"id": p.id, "variant_id": v.id, "title": p.title, "platform": v.platform, "label": P[v.platform]["label"], "type": p.content_type, "how": v.how, "url": v.url, "at": v.published_at.isoformat(),
              "metrics": latest.get(v.id, {})} for v, p in pubs]
    links_, per_day = [], {}
    for k in s.scalars(lq):
        rows = s.execute(select(Clicks.day, Clicks.count).where(Clicks.link_id == k.id, Clicks.day >= st, Clicks.day <= e)).all()
        n = sum(x[1] for x in rows)
        links_.append({"id": k.id, "label": k.label, "slug": k.slug, "kind": k.kind, "platform": k.platform, "clicks": n})
        for d, x in rows:
            t = per_day.setdefault(d, {"website": 0, "discord": 0})
            t[k.kind] += x
    days = []
    d = date.fromisoformat(st)
    while d.isoformat() <= e and len(days) < 400:
        days.append({"day": d.isoformat()} | per_day.get(d.isoformat(), {"website": 0, "discord": 0}))
        d += timedelta(days=1)
    by_platform = {}
    for x in posts:
        t = by_platform.setdefault(x["platform"], {"label": x["label"], "posts": 0, "metrics": {}})
        t["posts"] += 1
        for k, m in x["metrics"].items():
            t["metrics"][k] = t["metrics"].get(k, 0) + m["value"]
    return {"start": st, "end": e, "posts": posts, "links": sorted(links_, key=lambda x: -x["clicks"]), "days": days, "by_platform": by_platform,
            "website_clicks": sum(x["clicks"] for x in links_ if x["kind"] == "website"), "discord_clicks": sum(x["clicks"] for x in links_ if x["kind"] == "discord")}


def followers(s, ws, a_day, b_day):
    out = []
    for ac in s.scalars(select(Account).where(Account.workspace_id == ws)):
        ms = s.scalars(select(Metric).where(Metric.account_id == ac.id, Metric.name == "followers", Metric.day <= b_day).order_by(Metric.day)).all()
        if ms:
            first = next((m for m in reversed(ms) if m.day <= a_day), ms[0])
            out.append({"account": ac.name, "platform": P[ac.platform]["label"], "now": ms[-1].value, "day": ms[-1].day, "source": ms[-1].source, "change": ms[-1].value - first.value if first is not ms[-1] else None, "since": first.day})
    return out


@r.get("/ws/{ws}/analytics")
def analytics(ws: int, start: str = "", end: str = "", campaign: int = 0, platform: str = "", c: Ctx = Depends(ctx)):
    c.need(ws, "analytics")
    tz = ZoneInfo(c.user.tz)
    st, e, a, b = span(start, end, tz)
    now_ = facts(c.s, ws, st, e, a, b, campaign, platform)
    n = (date.fromisoformat(e) - date.fromisoformat(st)).days + 1
    pe, ps = (date.fromisoformat(st) - timedelta(days=1)).isoformat(), (date.fromisoformat(st) - timedelta(days=n)).isoformat()
    prev = facts(c.s, ws, ps, pe, a - timedelta(days=n), a, campaign, platform)
    return now_ | {"previous": {"start": ps, "end": pe, "posts": len(prev["posts"]), "website_clicks": prev["website_clicks"], "discord_clicks": prev["discord_clicks"]},
                   "followers": followers(c.s, ws, st, e), "metric_names": METRICS, "findings": findings(now_), "links_public": bool(config.PUBLIC_URL)}


def findings(f):
    """Plain observations from recorded numbers. No guesses, and small samples are said to be small."""
    out = []
    P_ = f["posts"]
    if not P_:
        return [{"type": "Fact", "text": "Nothing was published in this period, so there is nothing to compare."}]
    for name, lab in (("views", "views"), ("likes", "likes")):
        groups = {}
        for x in P_:
            if name in x["metrics"]:
                groups.setdefault((x["platform"], x["type"]), []).append(x["metrics"][name]["value"])
        by = {}
        for (pl, ty), v in groups.items():
            by.setdefault(pl, []).append((sum(v) / len(v), len(v), ty))
        for pl, g in by.items():
            g.sort(reverse=True)
            if len(g) > 1 and g[0][0] > g[-1][0]:
                small = min(x[1] for x in g) < 5
                out.append({"type": "Pattern", "text": f"On {P[pl]['label']}, “{g[0][2]}” posts averaged {g[0][0]:,.0f} {lab} ({g[0][1]} posts) and “{g[-1][2]}” averaged {g[-1][0]:,.0f} ({g[-1][1]})." + (" That is too few posts to be sure." if small else "")})
        if out:
            break
    none = [x for x in P_ if not x["metrics"]]
    if none:
        out.append({"type": "Fact", "text": f"{len(none)} of {len(P_)} published posts have no numbers yet, so they aren't in any comparison."})
    top = next((k for k in f["links"] if k["clicks"]), None)
    if top:
        out.append({"type": "Fact", "text": f"The link with the most clicks was “{top['label']}” with {top['clicks']:,.0f}."})
    ds = sorted({x["at"][:10] for x in P_})
    gaps = [(date.fromisoformat(b) - date.fromisoformat(a)).days for a, b in zip(ds, ds[1:])]
    if gaps and max(gaps) > 7:
        out.append({"type": "Fact", "text": f"The longest gap between posts was {max(gaps)} days."})
    kinds = {x["type"] for x in P_}
    if len(P_) >= 4 and len(kinds) == 1:
        out.append({"type": "Suggestion", "text": f"Every post was the same kind (“{kinds.pop()}”). Trying another kind would give you something to compare."})
    return out


@r.get("/ws/{ws}/report.{fmt}")
def report(ws: int, fmt: str, start: str = "", end: str = "", campaign: int = 0, c: Ctx = Depends(ctx)):
    from html import escape as h
    d = analytics(ws, start, end, campaign, "", c)
    w = c.s.get(Workspace, ws)
    camp = c.s.get(Campaign, campaign) if campaign else None
    if camp and camp.workspace_id != ws:
        raise HTTPException(404, "Not found")
    name = camp.name if camp else w.name
    if fmt == "csv":
        buf = io.StringIO()
        o = csv.writer(buf)
        safe = lambda v: "'" + v if isinstance(v, str) and v[:1] in "=+-@\t" else v  # noqa: E731  stops spreadsheet formulas
        cols = list(METRICS)
        o.writerow(["Published", "Platform", "Title", "Type", "How", "Address", *METRICS.values()])
        for x in d["posts"]:
            o.writerow([x["at"], x["label"], safe(x["title"]), x["type"], x["how"], safe(x["url"]), *[x["metrics"].get(k, {}).get("value", "") for k in cols]])
        o.writerow([])
        o.writerow(["Link", "Goes to", "Clicks"])
        for k in d["links"]:
            o.writerow([safe(k["label"]), k["kind"], k["clicks"]])
        return Response("\ufeff" + buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{slugify(name)}-{d["start"]}-to-{d["end"]}.csv"'})
    if fmt != "html":
        raise HTTPException(404, "Not found")

    def delta(a, b):
        return f"{a - b:+,.0f} on the {(date.fromisoformat(d['end']) - date.fromisoformat(d['start'])).days + 1} days before" if a != b else "same as the period before"
    prev = d["previous"]
    tot = {}
    for k in ("posts", "website_clicks", "discord_clicks"):
        tot[k] = len(d["posts"]) if k == "posts" else d[k]
    rows = "".join(f"<tr><td>{h(datetime.fromisoformat(x['at']).astimezone(ZoneInfo(c.user.tz)).strftime('%d %b %Y'))}<td>{h(x['label'])}<td>{h(x['title'])}<td>{'By the studio' if x['how'] == 'auto' else 'By hand'}<td class=n>"
                   + "<td class=n>".join(f"{x['metrics'][k]['value']:,.0f}" if k in x["metrics"] else "–" for k in ("views", "likes", "comments", "shares")) for x in d["posts"])
    lrows = "".join(f"<tr><td>{h(k['label'])}<td>{'Discord invite' if k['kind'] == 'discord' else 'Website'}<td>{h(P[k['platform']]['label']) if k['platform'] else '–'}<td class=n>{k['clicks']:,}" for k in d["links"])
    frows = "".join(f"<tr><td>{h(x['platform'])}: {h(x['account'])}<td class=n>{x['now']:,.0f}<td class=n>{'–' if x['change'] is None else format(x['change'], '+,.0f')}<td>{x['day']}, {'typed in' if x['source'] == 'manual' else x['source']}" for x in d["followers"])
    targets = ""
    if camp and camp.targets:
        have = {"posts": tot["posts"], "website_clicks": tot["website_clicks"], "discord_clicks": tot["discord_clicks"]}
        targets = "<h2>Targets</h2><table><tr><th>Target<th class=n>Goal<th class=n>So far" + "".join(f"<tr><td>{h(k.replace('_', ' ').capitalize())}<td class=n>{v:,.0f}<td class=n>{have.get(k, '–')}" for k, v in camp.targets.items()) + "</table>"
    ap = c.s.scalar(select(func.count()).select_from(Decision).join(Post, Post.id == Decision.post_id).where(Post.workspace_id == ws, Decision.kind == "approved", Decision.at >= span(start, end, ZoneInfo(c.user.tz))[2], *([Post.campaign_id == campaign] if campaign else [])))
    html = f"""<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content="width=device-width"><title>{h(name)} report</title><style>
body{{font:15px/1.5 Inter,system-ui,sans-serif;color:#1c1828;max-width:860px;margin:40px auto;padding:0 20px}}h1{{font-size:28px;margin:0}}h2{{font-size:18px;margin:32px 0 8px}}.s{{color:#625b73}}
.k{{display:grid;grid-template-columns:repeat(3,1fr);gap:16px;margin:24px 0}}.k b{{display:block;font-size:30px;line-height:1.2}}.k div{{border-top:3px solid #7a35d6;padding-top:8px}}
table{{border-collapse:collapse;width:100%}}th,td{{text-align:left;padding:6px 8px;border-bottom:1px solid #ddd8e6;vertical-align:top}}th{{font-size:13px;color:#625b73}}.n{{text-align:right;font-variant-numeric:tabular-nums}}
@media(max-width:600px){{.k{{grid-template-columns:1fr}}table{{font-size:13px}}}}@media print{{body{{margin:0}}tr{{break-inside:avoid}}}}</style>
<h1>{h(name)}</h1><p class=s>{d['start']} to {d['end']}. Made {datetime.now(ZoneInfo(c.user.tz)).strftime('%d %b %Y %H:%M')} by UGN Marketing.</p>
<div class=k><div><b>{tot['posts']:,}</b>Posts published<br><span class=s>{delta(tot['posts'], prev['posts'])}</span></div><div><b>{tot['website_clicks']:,}</b>Website link clicks<br><span class=s>{delta(tot['website_clicks'], prev['website_clicks'])}</span></div>
<div><b>{tot['discord_clicks']:,}</b>Discord invite clicks<br><span class=s>{delta(tot['discord_clicks'], prev['discord_clicks'])}</span></div></div>
<h2>What the numbers show</h2><ul>{''.join(f"<li><b>{x['type']}:</b> {h(x['text'])}" for x in d['findings'])}</ul>{targets}
<h2>Published posts</h2>{f'<table><tr><th>Date<th>Platform<th>Post<th>Posted<th class=n>Views<th class=n>Likes<th class=n>Comments<th class=n>Shares{rows}</table>' if rows else '<p>None in this period.</p>'}
<h2>Tracked links</h2>{f'<table><tr><th>Link<th>Goes to<th>Used on<th class=n>Clicks{lrows}</table>' if lrows else '<p>No tracked links.</p>'}
<h2>Followers</h2>{f'<table><tr><th>Account<th class=n>Followers<th class=n>Change<th>Recorded{frows}</table>' if frows else '<p>No follower numbers have been recorded.</p>'}
<h2>How to read this</h2><ul class=s><li>A dash means nobody has recorded that number. It doesn't mean zero.<li>A click on a Discord invite isn't a join. The studio can't see who joined.<li>Clicks from known bots are left out.<li>Platforms count views differently, so compare a platform with itself.<li>{ap or 0} approvals were recorded in this period.</ul></html>"""
    return HTMLResponse(html, headers={"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'"})


@r.get("/ws/{ws}/dashboard")
def dashboard(ws: int, c: Ctx = Depends(ctx)):
    c.need(ws, "view")
    s, tz = c.s, ZoneInfo(c.user.tz)
    st = dict(s.execute(select(Post.status, func.count()).where(Post.workspace_id == ws).group_by(Post.status)).all())

    def some(*w, order=Post.scheduled_at, n=6):
        return [{"id": p.id, "title": p.title, "status": p.status, "at": p.scheduled_at.isoformat() if p.scheduled_at else None, "platforms": list(s.scalars(select(Variant.platform).where(Variant.post_id == p.id)))}
                for p in s.scalars(select(Post).where(Post.workspace_id == ws, *w).order_by(order).limit(n))]
    stuck = [{"id": p.id, "title": p.title, "platform": P[v.platform]["label"], "status": v.status, "error": v.error} for v, p in s.execute(
        select(Variant, Post).join(Post, Post.id == Variant.post_id).where(Post.workspace_id == ws, Variant.status.in_(("failed", "unknown", "missed", "ready"))).order_by(Post.scheduled_at.desc()).limit(8))]
    d = {"counts": st, "next": some(Post.scheduled_at >= now() - timedelta(hours=1), Post.status.in_(("idea", "draft", "production", "review", "changes", "approved", "scheduled"))),
         "review": some(Post.status == "review"), "stuck": stuck,
         "booked": booked.grouped(s.scalars(select(Booked).where(Booked.workspace_id == ws, Booked.status == "scheduled", Booked.at >= now() - timedelta(hours=1)).order_by(Booked.at).limit(24)))[:6],
         "booked_failed": booked.grouped(s.scalars(select(Booked).where(Booked.workspace_id == ws, Booked.status == "failed", Booked.at >= now() - timedelta(days=7)).order_by(Booked.at.desc()).limit(8))),
         "campaigns": s.scalar(select(func.count()).select_from(Campaign).where(Campaign.workspace_id == ws, Campaign.status == "active")),
         "accounts": [row(a, "secret", "meta") for a in s.scalars(select(Account).where(Account.workspace_id == ws))],
         "missing_logos": brand.strip_logos(s)[1], "jobs": s.scalar(select(func.count()).select_from(Job).where(Job.workspace_id == ws, Job.queue == "video", Job.status.in_(("queued", "running"))))}
    if c.can(ws, "analytics"):
        a, e, x, y = span("", "", tz)
        f = facts(s, ws, a, e, x, y)
        d["numbers"] = {"posts": len(f["posts"]), "website": f["website_clicks"], "discord": f["discord_clicks"], "days": f["days"], "links": len(f["links"]), "public": bool(config.PUBLIC_URL)}
    return d


# --- knowledge ----------------------------------------------------------------------------------------
class Know(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=10000)
    source: str = ""
    status: str = Field("draft", pattern="^(draft|approved)$")


@r.get("/knowledge")
def knowledge(q: str = "", c: Ctx = Depends(ctx)):
    x = select(Knowledge)
    if q:
        x = x.where(Knowledge.title.icontains(q, autoescape=True) | Knowledge.body.icontains(q, autoescape=True))
    return [row(k) for k in c.s.scalars(x.order_by(Knowledge.title))]


@r.post("/knowledge")
def add_know(b: Know, c: Ctx = Depends(ctx)):
    c.need_network("create")
    if b.status == "approved":
        c.need_network("brand")
    k = Knowledge(**b.model_dump())
    c.s.add(k)
    c.s.flush()
    c.audit("knowledge.add", k.title, k.status)
    return row(k)


@r.put("/knowledge/{id}")
def edit_know(id: int, b: Know, c: Ctx = Depends(ctx)):
    c.need_network("create")
    k = c.s.get(Knowledge, id)
    if not k:
        raise HTTPException(404, "Not found")
    if b.status == "approved" or k.status == "approved":
        c.need_network("brand")
    for a, v in b.model_dump().items():
        setattr(k, a, v)
    c.audit("knowledge.edit", k.title, k.status)
    return row(k)


@r.delete("/knowledge/{id}")
def del_know(id: int, c: Ctx = Depends(ctx)):
    c.need_network("brand")
    k = c.s.get(Knowledge, id)
    if k:
        c.s.delete(k)
        c.audit("knowledge.delete", k.title)
    return {"ok": True}


# --- brand voice -----------------------------------------------------------------------------------------
class Voice(BaseModel):
    full_name: str = ""
    tone: str = ""
    description: str = ""
    audience: str = ""
    cta: str = ""
    emoji: str = ""
    website: str = ""
    discord: str = ""
    prohibited: list[str] = []
    preferred: list[str] = []
    required_tags: list[str] = []
    disclaimers: list[str] = []


@r.get("/ws/{ws}/voice")
def voice(ws: int, c: Ctx = Depends(ctx)):
    c.need(ws, "view")
    return Voice(**(c.s.get(Workspace, ws).voice or {}))


@r.put("/ws/{ws}/voice")
def put_voice(ws: int, b: Voice, c: Ctx = Depends(ctx)):
    w = c.s.get(Workspace, ws)
    c.need(ws, "brand" if w and w.kind == "network" else "accounts")
    if b.discord and not rules.invite(b.discord):
        raise HTTPException(400, "That isn't a Discord invite link.")
    if any(not re.fullmatch(r"#\w+", t) for t in b.required_tags):
        raise HTTPException(400, "Hashtags need to start with # and have no spaces.")
    w.voice = b.model_dump()
    c.audit("voice.edit", w.name, ws=ws)
    return w.voice


# --- social accounts -------------------------------------------------------------------------------------
class AccountIn(BaseModel):
    platform: str
    provider: str = Field("manual", pattern="^(manual|discord|buffer)$")
    name: str = Field(min_length=1, max_length=160)
    profile_url: str = Field("", max_length=300, pattern=r"^(https?://\S+)?$")
    secret: str = Field("", max_length=2000)
    meta: dict[str, str] = {}


def aview(a):
    return row(a, "secret") | {"label": P[a.platform]["label"], "has_secret": bool(a.secret)}


@r.get("/ws/{ws}/accounts")
def accounts(ws: int, c: Ctx = Depends(ctx)):
    c.need(ws, "view")
    return [aview(a) for a in c.s.scalars(select(Account).where(Account.workspace_id == ws).order_by(Account.platform))]


@r.post("/ws/{ws}/accounts")
def add_account(ws: int, b: AccountIn, c: Ctx = Depends(ctx)):
    c.need(ws, "accounts")
    if b.platform not in P or (b.provider != "manual" and b.provider not in P[b.platform]["auto"]):
        raise HTTPException(400, "That platform can't be connected this way.")
    meta, status = {}, "manual"
    try:
        if b.provider == "discord":
            publish.discord_url(b.secret)
            meta, status = publish.discord_test(b.secret), "ok"
        elif b.provider == "buffer":
            ch = next((x for x in publish.buffer_channels(b.secret) if x["channel_id"] == b.meta.get("channel_id") and x["platform"] == b.platform), None)
            if not ch:
                raise HTTPException(400, "Pick one of the channels in your Buffer account.")
            meta, status = ch, "ok"
    except (publish.Refused, publish.Retry, publish.Unknown) as e:
        raise HTTPException(400, str(e))
    except publish.httpx.HTTPError as e:
        raise HTTPException(502, f"Couldn't reach {b.provider.title()} ({type(e).__name__}).")
    a = Account(workspace_id=ws, platform=b.platform, provider=b.provider, name=b.name, profile_url=b.profile_url, secret=security.encrypt(b.secret) if b.provider != "manual" else "", meta=meta, status=status,
                last_ok=now() if status == "ok" else None)
    c.s.add(a)
    c.s.flush()
    if b.provider == "buffer":
        booked.changed(c.s, ws)
    c.audit("account.connect", f"{a.platform}: {a.name}", b.provider, ws)
    return aview(a)


class Key(BaseModel):
    secret: str = Field(max_length=2000)


@r.post("/ws/{ws}/accounts/buffer-channels")
def channels(ws: int, b: Key, c: Ctx = Depends(ctx)):
    c.need(ws, "accounts")
    try:
        return publish.buffer_channels(b.secret)
    except (publish.Refused, publish.Retry, publish.Unknown) as e:
        raise HTTPException(400, str(e))
    except publish.httpx.HTTPError as e:
        raise HTTPException(502, f"Couldn't reach Buffer ({type(e).__name__}).")


@r.delete("/accounts/{id}")
def revoke(id: int, c: Ctx = Depends(ctx)):
    """Forget the credential. The account's name stays so old posts still make sense."""
    a = c.fetch(Account, id, "accounts")
    a.secret, a.status = "", "revoked"
    if a.provider == "buffer":
        booked.changed(c.s, a.workspace_id, a.platform)
    c.audit("account.revoke", f"{a.platform}: {a.name}", ws=a.workspace_id)
    return aview(a)


# --- administration ------------------------------------------------------------------------------------------
@r.get("/admin")
def admin(c: Ctx = Depends(ctx)):
    c.need_super()
    s = c.s
    du = shutil.disk_usage(config.DATA)
    size = sum(f.stat().st_size for f in config.MEDIA.rglob("*") if f.is_file())
    ages = {k: round(time.time() - v) for k, v in worker.alive.items()}
    return {"version": __version__, "public_url": config.PUBLIC_URL, "settings": {k: setting(s, k) for k in DEFAULTS},
            "health": {"disk_free_gb": round(du.free / 1e9, 1), "disk_total_gb": round(du.total / 1e9, 1), "media_mb": round(size / 1e6), "database_mb": round(config.DB_FILE.stat().st_size / 1e6, 1),
                       "workers": {k: (a < 30 or bool(s.scalar(select(Job.id).where(Job.queue == k, Job.status.in_(("running", "sending")))))) for k, a in ages.items()}, "worker_mode": config.WORKER, "ffmpeg": bool(_ff())},
            "jobs": [row(j, "payload", "key") for j in s.scalars(select(Job).order_by(Job.id.desc()).limit(50))],
            "backups": [{"name": p.name, "mb": round(p.stat().st_size / 1e6, 1), "at": datetime.fromtimestamp(p.stat().st_mtime).astimezone().isoformat()} for p in sorted(config.BACKUPS.glob("*.zip"), reverse=True)]}


def _ff():
    try:
        from ..video import ffmpeg
        return ffmpeg()
    except Exception:
        return None


@r.put("/admin/settings")
def settings(b: dict, c: Ctx = Depends(ctx)):
    c.need_super()
    for k, v in b.items():
        d = DEFAULTS.get(k)
        if d is None or type(v) is not type(d):
            raise HTTPException(400, f"“{k}” isn't a valid setting.")
        if k == "late_minutes" and not 5 <= v <= 1440:
            raise HTTPException(400, "Use between 5 and 1,440 minutes.")
        if k == "approved_hosts":
            v = sorted({h.strip().lower() for h in v if h.strip()})
            if any(not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", h) for h in v):
                raise HTTPException(400, "Write websites as names only, such as example.com.")
        put_setting(c.s, k, v)
        c.audit("settings.edit", k, str(v))
    return {k: setting(c.s, k) for k in DEFAULTS}


class UserIn(BaseModel):
    username: str = Field("", max_length=60)
    name: str = Field(min_length=1, max_length=120)
    password: str = Field("", max_length=200)
    is_super: bool = False
    active: bool = True
    roles: dict[int, str] = {}


@r.get("/admin/users")
def users(c: Ctx = Depends(ctx)):
    c.need_super()
    mem = {}
    for m in c.s.scalars(select(Member)):
        mem.setdefault(m.user_id, {})[m.workspace_id] = m.role
    return {"users": [row(u, "pw") | {"roles": mem.get(u.id, {})} for u in c.s.scalars(select(User).order_by(User.name))], "roles": {k: v[0] for k, v in ROLES.items()}}


def set_roles(c, u, roles):
    for m in c.s.scalars(select(Member).where(Member.user_id == u.id)):
        c.s.delete(m)
    c.s.flush()
    for ws, role in roles.items():
        w = c.s.get(Workspace, ws)
        if not role:
            continue
        if not w or role not in ROLES:
            raise HTTPException(400, "Unknown workspace or role")
        if role == "network_admin" and w.kind != "network":
            raise HTTPException(400, "Workspace Administrator is only for the main workspace.")
        c.s.add(Member(user_id=u.id, workspace_id=ws, role=role))


@r.post("/admin/users")
def add_user(b: UserIn, c: Ctx = Depends(ctx)):
    from .auth import strong
    c.need_super()
    n = b.username.strip().lower()
    if not re.fullmatch(r"[a-z0-9._-]{3,60}", n):
        raise HTTPException(400, "Usernames need 3 or more letters, numbers, dots or dashes.")
    if c.s.scalar(select(User.id).where(User.username == n)):
        raise HTTPException(409, "That username is taken.")
    u = User(username=n, name=b.name, pw=security.hash_password(strong(b.password)), is_super=b.is_super)
    c.s.add(u)
    c.s.flush()
    set_roles(c, u, b.roles)
    c.audit("user.add", n, str(b.roles))
    return row(u, "pw")


@r.put("/admin/users/{id}")
def edit_user(id: int, b: UserIn, c: Ctx = Depends(ctx)):
    from .auth import strong
    c.need_super()
    u = c.s.get(User, id)
    if not u:
        raise HTTPException(404, "Not found")
    if u.id == c.user.id and not (b.is_super and b.active):
        raise HTTPException(409, "You can't remove your own administrator access.")
    u.name, u.is_super, u.active = b.name, b.is_super, b.active
    if b.password:
        u.pw = security.hash_password(strong(b.password))
    if b.password or not b.active:
        for x in c.s.scalars(select(Login).where(Login.user_id == u.id, Login.token != c.login.token)):
            c.s.delete(x)
    set_roles(c, u, b.roles)
    c.audit("user.edit", u.username, f"super={b.is_super} active={b.active} roles={b.roles}" + (" new password" if b.password else ""))
    return row(u, "pw")


class WsIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)


@r.post("/admin/workspaces")
def add_ws(b: WsIn, c: Ctx = Depends(ctx)):
    """For additional independent projects."""
    c.need_super()
    if c.s.scalar(select(Workspace.id).where(Workspace.slug == slugify(b.name))):
        raise HTTPException(409, "There is already a workspace with that name.")
    w = Workspace(slug=slugify(b.name), name=b.name, kind="affiliate", color="#5ec8ff", voice={})
    c.s.add(w)
    c.s.flush()
    c.audit("workspace.add", w.name)
    return row(w)


@r.get("/admin/audit")
def audits(q: str = "", page: int = Query(1, ge=1), c: Ctx = Depends(ctx)):
    c.need_super()
    x = select(Audit)
    if q:
        x = x.where(Audit.action.icontains(q, autoescape=True) | Audit.target.icontains(q, autoescape=True) | Audit.username.icontains(q, autoescape=True))
    return [row(a) for a in c.s.scalars(x.order_by(Audit.id.desc()).offset((page - 1) * 100).limit(100))]


@r.post("/admin/backup")
def make_backup(c: Ctx = Depends(ctx)):
    c.need_super()
    c.audit("backup.create")
    c.s.commit()
    p = backup.create()
    return {"name": p.name, "mb": round(p.stat().st_size / 1e6, 1)}


@r.get("/admin/backup/{name}")
def get_backup(name: str, c: Ctx = Depends(ctx)):
    c.need_super()
    p = config.BACKUPS / Path(name).name
    if not re.fullmatch(r"studio-[\d-]+\.zip", name) or not p.exists():
        raise HTTPException(404, "Not found")
    c.audit("backup.download", name)
    return FileResponse(p, filename=name)


@r.get("/health")
def health(s=Depends(db)):
    s.scalar(select(User.id).limit(1))
    return {"ok": True}
