"""Posting. Automatic where a free or already-owned official route exists, otherwise a prepared package to post by hand.

The rule that matters most: never post twice. A request is marked "sending" in the database before it leaves, and if
the answer is lost the post becomes "unknown" and waits for a person. It is never sent again automatically.
"""
import base64
import json
import re
from datetime import timedelta
from urllib.parse import urlsplit

import httpx
from sqlalchemy import select

from . import brand, config, rules, security  # noqa: F401
from .core import audit, notify, setting
from .db import now, session
from .models import Account, Job, Media, Post, Variant
from .platforms import P, full_text

UA = {"User-Agent": "UGNMarketing/25"}
DISCORD = re.compile(r"/api/(?:v\d+/)?webhooks/(\d{5,25})/([\w-]{20,120})/?")
DISCORD_FILE = 20 * 1024 * 1024
BUFFER_API, BUFFER_UP = "https://api.buffer.com", "https://uploads.buffer.com/uploads"
BUFFER_SERVICE = {"twitter": "x"}
transport = None  # tests put a fake network here


class Refused(Exception):
    """The platform said no. Nothing was posted."""


class Retry(Exception):
    def __init__(self, msg, after=60):
        super().__init__(msg)
        self.after = after


class Unknown(Exception):
    """The request left but the answer didn't come back."""


def client(timeout=60):
    return httpx.Client(timeout=httpx.Timeout(timeout, connect=15), headers=UA, transport=transport, follow_redirects=False)


# --- Discord webhooks -------------------------------------------------------------------------
def discord_url(u):
    """Only real Discord webhook addresses, so this can't be pointed at anything else."""
    p = urlsplit(u.strip())
    m = DISCORD.fullmatch(p.path)
    if p.scheme != "https" or p.hostname not in ("discord.com", "discordapp.com", "canary.discord.com", "ptb.discord.com") or not m or p.port:
        raise Refused("That isn't a Discord webhook address.")
    return f"https://discord.com/api/v10/webhooks/{m[1]}/{m[2]}"


def discord_test(secret):
    with client() as c:
        r = c.get(discord_url(secret))
    if r.status_code != 200:
        raise Refused("Discord doesn't recognise this webhook. It may have been deleted.")
    d = r.json()
    return {"webhook": d.get("name"), "guild_id": d.get("guild_id"), "channel_id": d.get("channel_id")}


def discord_send(secret, meta, text, files):
    url = discord_url(secret)
    big = [f.name for f in files if f.size > DISCORD_FILE]
    if big:
        raise Refused(f"{', '.join(big)} is over Discord's 20 MB limit. Make a smaller version in the video studio.")
    payload = {"content": text, "allowed_mentions": {"parse": []}}
    handles = [open(config.MEDIA / f.path, "rb") for f in files]
    try:
        with client(180) as c:
            if files:
                payload["attachments"] = [{"id": i, "description": (f.alt or "")[:1000]} for i, f in enumerate(files)]
                r = c.post(url, params={"wait": "true"}, data={"payload_json": json.dumps(payload)},
                           files=[(f"files[{i}]", (_safe(f.name), h, f.mime)) for i, (f, h) in enumerate(zip(files, handles))])
            else:
                r = c.post(url, params={"wait": "true"}, json=payload)
    except (httpx.ConnectError, httpx.ConnectTimeout) as e:
        raise Retry(f"Couldn't reach Discord ({type(e).__name__}).")
    except httpx.HTTPError as e:
        raise Unknown(f"Discord didn't answer ({type(e).__name__}).")
    finally:
        for h in handles:
            h.close()
    if r.status_code == 429:
        raise Retry("Discord asked us to slow down.", float(r.headers.get("retry-after", 30)) + 1)
    if r.status_code >= 500:
        raise Unknown(f"Discord had a problem (error {r.status_code}).")
    if r.status_code >= 400:
        raise Refused(f"Discord refused the post (error {r.status_code}): {_msg(r)}")
    d = r.json()
    chan = d.get("channel_id") or meta.get("channel_id")
    link = f"https://discord.com/channels/{meta['guild_id']}/{chan}/{d['id']}" if meta.get("guild_id") else ""
    return {"id": d["id"], "url": link, "done": True}


def _safe(name):
    return re.sub(r"[^\w.\- ]", "_", name)[-100:]


def _msg(r):
    try:
        return str(r.json().get("message", ""))[:300]
    except ValueError:
        return ""


# --- Buffer (optional: only for people who already have a Buffer account) -----------------------
def gql(c, key, query, variables=None):
    r = c.post(BUFFER_API, headers={"Authorization": f"Bearer {key}"}, json={"query": query, "variables": variables or {}})
    if r.status_code in (401, 403):
        raise Refused("Buffer didn't accept the API key.")
    if r.status_code == 429:
        raise Retry("Buffer's limit was reached.", float(r.headers.get("retry-after", 900)))
    if r.status_code >= 500:
        raise Unknown(f"Buffer had a problem (error {r.status_code}).")
    try:
        d = r.json()
    except ValueError:
        raise Unknown("Buffer's answer couldn't be read.")
    if d.get("errors"):
        raise Refused("Buffer said: " + str(d["errors"][0].get("message", "error"))[:300])
    return d["data"]


def buffer_channels(key):
    with client() as c:
        orgs = gql(c, key, "query { account { organizations { id name } } }")["account"]["organizations"]
        out = []
        for o in orgs:
            for ch in gql(c, key, "query($i: ChannelsInput!) { channels(input: $i) { id name displayName service } }",
                          {"i": {"organizationId": o["id"]}})["channels"]:
                plat = BUFFER_SERVICE.get(ch["service"], ch["service"])
                if plat in P:
                    out.append({"org": o["id"], "org_name": o["name"], "channel_id": ch["id"], "platform": plat,
                                "name": ch.get("displayName") or ch["name"]})
        return out


def buffer_upload(c, key, org, m):
    b64 = lambda v: base64.b64encode(v.encode()).decode()  # noqa: E731
    if m.size > 95 * 1024 * 1024:
        raise Refused(f"{m.name} is over 95 MB, the most this version can send to Buffer. Make a smaller version in the video studio.")
    with open(config.MEDIA / m.path, "rb") as f:
        r = c.post(BUFFER_UP, content=f, headers={
            "Authorization": f"Bearer {key}", "Tus-Resumable": "1.0.0", "Content-Type": "application/offset+octet-stream",
            "Upload-Length": str(m.size), "Content-Length": str(m.size),
            "Upload-Metadata": f"filename {b64(_safe(m.name))},organizationId {b64(org)}"})
    if r.status_code >= 500 or r.status_code == 429:
        raise Retry("Buffer couldn't take the file just now.", 120)
    if r.status_code >= 400:
        raise Refused(f"Buffer refused the file (error {r.status_code}): {_msg(r)}")
    d = r.json()
    return d.get("id") or d["asset"]["id"]


def buffer_send(key, meta, platform, text, title, files):
    assets, video = [], next((f for f in files if f.kind == "video"), None)
    with client(600) as c:
        try:  # nothing is public until createPost, so problems up to here are safe to try again
            for f in files:
                aid = buffer_upload(c, key, meta["org"], f)
                assets.append({"video": {"id": aid}} if f.kind == "video" else {"image": {"id": aid, "metadata": {"altText": f.alt or ""}}})
            for a in assets:
                buffer_ready(c, key, meta["org"], next(iter(a.values()))["id"])
        except (httpx.HTTPError, Unknown) as e:
            raise Retry(f"Sending the media to Buffer didn't work ({type(e).__name__}).", 120)
        tall = bool(video and video.height > video.width)
        md = {
            "instagram": {"instagram": {"type": "reel" if video else "post", "shouldShareToFeed": True}},
            "facebook": {"facebook": {"type": "reel" if tall else "post"}},
            "youtube": {"youtube": {"type": "short" if video and video.height >= video.width and video.duration <= 180 else "regularVideo",
                                    "title": title, "categoryId": "20", "madeForKids": False}},
            "tiktok": {"tiktok": {"title": title}},
        }.get(platform)
        inp = {"text": text, "channelId": meta["channel_id"], "schedulingType": "automatic", "mode": "shareNow", "assets": assets}
        if md:
            inp["metadata"] = md
        try:
            d = gql(c, key, "mutation($i: CreatePostInput!) { createPost(input: $i) { __typename ... on PostActionSuccess { post { id } } ... on MutationError { message } } }", {"i": inp})
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:
            raise Retry(f"Couldn't reach Buffer ({type(e).__name__}).")
        except httpx.HTTPError as e:
            raise Unknown(f"Buffer didn't answer ({type(e).__name__}).")
    d = d["createPost"]
    if not d.get("post"):
        raise Refused("Buffer said: " + str(d.get("message", "no reason given"))[:300])
    return {"id": d["post"]["id"], "url": "", "done": False}


def buffer_ready(c, key, org, aid):
    import time
    for wait in (0, 3, 5, 10, 20, 40, 60, 60):
        time.sleep(wait if transport is None else 0)
        e = gql(c, key, "query($i: AssetsInput!) { assets(input: $i) { edges { node { id status } } } }", {"i": {"organizationId": org, "ids": [aid]}})["assets"]["edges"]
        st = e[0]["node"]["status"] if e else "processing"
        if st == "ready":
            return
        if st == "failed":
            raise Refused("Buffer couldn't process the media.")
    raise Retry("Buffer is still processing the media.", 180)


def buffer_status(key, remote_id):
    with client() as c:
        p = gql(c, key, "query($i: PostInput!) { post(input: $i) { id status externalLink error { message } } }", {"i": {"id": remote_id}})["post"]
    return p["status"], p.get("externalLink") or "", (p.get("error") or {}).get("message", "")


def buffer_metrics(key, remote_id):
    with client() as c:
        p = gql(c, key, "query($i: PostInput!) { post(input: $i) { metrics { type value } metricsUpdatedAt } }", {"i": {"id": remote_id}})["post"]
    return {m["type"]: m["value"] for m in p.get("metrics") or [] if m.get("value") is not None}


# --- Queue ------------------------------------------------------------------------------------
def media_for(s, post, v):
    return [m for m in (s.get(Media, i) for i in ((v.media if v.media is not None else post.media) or [])) if m]


def enqueue(s, post):
    """One job per platform. The unique key means the same version can't be queued twice."""
    for v in s.scalars(select(Variant).where(Variant.post_id == post.id)):
        if v.status in ("published", "cancelled", "unknown", "publishing"):
            continue
        v.status, v.error = "queued", ""
        s.add(Job(queue="publish", workspace_id=post.workspace_id, key=f"variant:{v.id}", run_at=post.scheduled_at,
                  label=f"{P[v.platform]['label']}: {post.title}", payload={"variant_id": v.id, "rev": post.rev}))


def unqueue(s, post, to="draft"):
    """Take waiting jobs out of the queue. Anything already on its way is left alone."""
    for v in s.scalars(select(Variant).where(Variant.post_id == post.id)):
        for j in s.scalars(select(Job).where(Job.key == f"variant:{v.id}", Job.status == "queued")):
            if v.status == "publishing":
                continue
            j.status, j.key = "cancelled", None
        if v.status in ("queued", "ready", "missed", "failed", "draft"):
            v.status = to


def rollup(s, post):
    """The post's status follows its platforms."""
    s.flush()
    st = [v.status for v in s.scalars(select(Variant).where(Variant.post_id == post.id, Variant.status != "cancelled"))]
    if not st:
        return
    if all(x == "published" for x in st):
        post.status = "published"
    elif any(x in ("queued", "ready", "publishing") for x in st):
        post.status = "publishing" if any(x != "queued" for x in st) else "scheduled"
    elif any(x in ("failed", "unknown", "missed") for x in st):
        post.status = "failed"


def finish(s, v, post, how, remote_id="", url="", when=None):
    v.status, v.how, v.published_at, v.error = "published", how, when or now(), ""
    v.remote_id, v.url = remote_id or v.remote_id, url or v.url
    rollup(s, post)
    audit(s, "post.published", f"{P[v.platform]['label']}: {post.title}", f"{how} {v.url}", post.workspace_id)
    if how == "auto":
        notify(s, post.workspace_id, "publish", "published", f"Posted to {P[v.platform]['label']}: {post.title}", f"/posts/{post.id}")


def _fail(s, job, v, post, status, text):
    v.status, v.error = status, text
    job.status, job.error, job.key = ("unknown" if status == "unknown" else "failed"), text, None
    rollup(s, post)
    audit(s, f"post.{status}", f"{P[v.platform]['label']}: {post.title}", text, post.workspace_id)
    notify(s, post.workspace_id, "publish", "failed", f"{P[v.platform]['label']} needs you: {post.title}. {text}", f"/posts/{post.id}")


def run(job_id):
    # 1. decide, and write down that we're about to send
    with session() as s:
        job = s.get(Job, job_id)
        v = s.get(Variant, job.payload["variant_id"])
        post = s.get(Post, v.post_id) if v else None
        if not v or job.status != "running":
            return
        lab = P[v.platform]["label"]
        acc = s.get(Account, v.account_id) if v.account_id else None
        if v.status == "publishing" and v.remote_id:
            stage = "confirm"
        else:
            stage = "send"
            if v.status != "queued" or post.status not in ("scheduled", "publishing") or post.approved_rev != post.rev or job.payload["rev"] != post.rev:
                job.status, job.key, job.error = "cancelled", None, "The post changed after it was queued."
                return
            bad = rules.blocks(rules.check(s, post))
            if bad:
                _fail(s, job, v, post, "failed", "Stopped by the brand check: " + "; ".join(b["label"] for b in bad[:3]) + ".")
                return
            late = (now() - job.run_at).total_seconds() / 60 if job.attempts <= 1 else 0
            if late > setting(s, "late_minutes"):
                _fail(s, job, v, post, "missed", f"The studio was off at the planned time ({round(late)} minutes ago), so it wasn't posted late without asking.")
                return
            if not acc or acc.provider == "manual":
                v.status, job.status, job.key = "ready", "done", None
                rollup(s, post)
                notify(s, post.workspace_id, "publish", "manual", f"Time to post on {lab}: {post.title}", f"/posts/{post.id}")
                return
            if acc.workspace_id != post.workspace_id or acc.platform != v.platform or acc.status == "revoked":
                _fail(s, job, v, post, "failed", f"The {lab} account isn't connected to this workspace any more.")
                return
            v.status, job.status = "publishing", "sending"
            rollup(s, post)
            audit(s, "post.sending", f"{lab}: {post.title}", acc.name, post.workspace_id)
        try:
            secret = security.decrypt(acc.secret)
        except (ValueError, AttributeError) as e:
            _fail(s, job, v, post, "failed", str(e))
            return
        files = media_for(s, post, v)
        text, title, meta, provider = full_text(v.platform, v.caption, v.hashtags, post.link), v.title, dict(acc.meta or {}), acc.provider
        platform, remote_id, tries = v.platform, v.remote_id, job.attempts

    # 2. talk to the platform, holding no database lock
    res = err = None
    try:
        if stage == "confirm":
            st, url, why = buffer_status(secret, remote_id)
            if st == "sent":
                res = {"id": remote_id, "url": url, "done": True}
            elif st == "error":
                raise Refused("Buffer couldn't post it: " + (why or "no reason given"))
            else:
                res = {"id": remote_id, "url": "", "done": False}
        elif provider == "discord":
            res = discord_send(secret, meta, text, files)
        else:
            res = buffer_send(secret, meta, platform, text, title, files)
    except (Refused, Retry, Unknown) as e:
        err = e
    except httpx.HTTPError as e:
        err = Retry(f"Network problem ({type(e).__name__}).") if stage == "confirm" else Unknown(f"Network problem ({type(e).__name__}).")
    except Exception as e:  # anything unforeseen after sending started is treated as "we don't know"
        err = Unknown(f"Unexpected problem ({type(e).__name__}).") if stage == "send" else Retry(f"Unexpected problem ({type(e).__name__}).")

    # 3. record what happened
    with session() as s:
        job, v = s.get(Job, job_id), s.get(Variant, job.payload["variant_id"])
        post = s.get(Post, v.post_id)
        acc = s.get(Account, v.account_id) if v.account_id else None
        if stage == "confirm" and isinstance(err, Unknown):
            err = Retry(str(err))
        if res and res["done"]:
            job.status, job.key, job.progress = "done", None, 1
            if acc:
                acc.status, acc.last_ok, acc.last_error = "ok", now(), ""
            finish(s, v, post, "auto", res["id"], res["url"])
        elif res or (stage == "confirm" and isinstance(err, Retry)):
            if res:
                v.remote_id = res["id"]
            if tries >= 12:
                _fail(s, job, v, post, "unknown", "Buffer accepted the post but never confirmed it went out. Check Buffer.")
            else:
                job.status, job.run_at = "queued", now() + timedelta(seconds=min(30 * 2 ** max(0, tries - 1), 1800))
        elif isinstance(err, Retry):
            if tries >= 5:
                _fail(s, job, v, post, "failed", f"{err} Gave up after {tries} tries. Nothing was posted.")
            else:
                v.status, job.status, job.error = "queued", "queued", str(err)
                job.run_at = now() + timedelta(seconds=max(err.after, 60 * 2 ** (tries - 1)))
        elif isinstance(err, Unknown):
            _fail(s, job, v, post, "unknown", f"{err} It may or may not have been posted. Look at the account, then tell the studio.")
        else:
            if acc:
                acc.status, acc.last_error = "error", str(err)[:500]
            _fail(s, job, v, post, "failed", str(err))
