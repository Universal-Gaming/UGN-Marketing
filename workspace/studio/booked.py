"""Shows posts that are already booked in Buffer or Metricool. Read only: nothing here can send, change or cancel a post.

Buffer is read live with the key of a connected account. Metricool's API needs a paid plan, so its posts come from a file.
"""
import hashlib
import json
import logging
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

import httpx
from fastapi import HTTPException
from sqlalchemy import select

from . import config, publish, security
from .db import now, session
from .models import Account, Booked, Setting, Variant, Workspace
from .platforms import P

log = logging.getLogger("studio.booked")
FILE = "booked-posts.json"
THUMBS = {"images.buffer.com", "buffer-media-uploads.s3.amazonaws.com", "static.metricool.com"}
STATUS = {"scheduled": "scheduled", "sending": "scheduled", "needs_approval": "scheduled", "error": "failed", "sent": "published"}
BACK = timedelta(days=14)


def _thumb(u):
    p = urlsplit(u or "")
    return u if p.scheme == "https" and p.hostname in THUMBS and len(u) <= 900 else ""


def _link(u):
    return u if u and urlsplit(u).scheme == "https" and len(u) <= 600 else ""


def _first(text):
    return next((x.strip() for x in (text or "").splitlines() if x.strip()), "Post without words")[:200]


def state(s, ws):
    r = s.get(Setting, f"booked:{ws}")
    return dict(r.value) if r else {}


def _state(s, ws, **k):
    r = s.get(Setting, f"booked:{ws}")
    if r:
        r.value = {**r.value, **k}
    else:
        s.add(Setting(key=f"booked:{ws}", value=k))


def _put(s, ws, rows):
    old = {(b.source, b.remote_id, b.platform): b for b in s.scalars(select(Booked).where(Booked.workspace_id == ws))}
    for r in rows:
        k = (r["source"], r["remote_id"], r["platform"])
        b = old.get(k)
        if not b:
            b = old[k] = Booked(workspace_id=ws, source=k[0], remote_id=k[1], platform=k[2])
            s.add(b)
        for f in ("at", "status", "title", "text", "thumb", "kind", "url", "error"):
            setattr(b, f, r[f])
        b.seen = now()
    return old


def load_file(s, ws, data):
    """A list of booked posts saved from Buffer and Metricool. It replaces what an earlier file said."""
    if not isinstance(data, dict) or data.get("format") != "fbnc-booked-posts" or not isinstance(data.get("posts"), list) or len(data["posts"]) > 5000:
        raise HTTPException(400, "That isn't a list of booked posts.")
    live = state(s, ws).get("platforms", [])  # read straight from Buffer, which is always newer than a file
    rows = []
    try:
        for p in data["posts"]:
            if p["source"] not in ("buffer", "metricool") or p["platform"] not in P or (p["source"] == "buffer" and p["platform"] in live):
                continue
            at = datetime.fromisoformat(p["at"].replace("Z", "+00:00"))
            if at.tzinfo is None:
                raise ValueError
            rows.append(dict(source=p["source"], remote_id=str(p["id"])[:80], platform=p["platform"], at=at.astimezone(timezone.utc),
                             status=p["status"] if p["status"] in ("scheduled", "published", "failed") else "scheduled", title=str(p.get("title") or _first(p.get("text")))[:200],
                             text=str(p.get("text") or "")[:10000], thumb=_thumb(p.get("thumb")), kind=str(p.get("kind") or "")[:20], url=_link(p.get("url")), error=str(p.get("error") or "")[:500]))
    except (KeyError, TypeError, ValueError, AttributeError):
        raise HTTPException(400, "Part of that list can't be read, so nothing was changed.")
    have = _put(s, ws, rows)
    keep = {(r["source"], r["remote_id"], r["platform"]) for r in rows}
    for k, b in have.items():
        if k not in keep and k[0] in {r["source"] for r in rows} and not (k[0] == "buffer" and k[2] in live):
            s.delete(b)
    _state(s, ws, file=str(data.get("taken") or now().isoformat())[:40])
    return len(rows)


def load_waiting():
    """Picks up a list placed beside the program, once."""
    p = next((d / FILE for d in (config.ROOT, config.DATA) if (d / FILE).is_file()), None)
    if not p:
        return
    raw = p.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    try:
        with session() as s:
            w = s.scalar(select(Workspace.id).where(Workspace.kind == "network"))
            if w and state(s, w).get("sha") != digest:
                load_file(s, w, json.loads(raw))
                _state(s, w, sha=digest)
    except (HTTPException, ValueError) as e:
        log.warning("%s was skipped: %s", p.name, getattr(e, "detail", e))


def _fetch(key, org, channels):
    out, cur = [], None
    since = (now() - BACK).isoformat().replace("+00:00", "Z")
    with publish.client() as c:
        for _ in range(20):
            page = f"first: 50, after: {json.dumps(cur)}" if cur else "first: 50"
            d = publish.gql(c, key, "query($i: PostsInput!) { posts(input: $i, " + page + ") { edges { node { id text status via dueAt channelId externalLink error { message } assets { type thumbnail } } } pageInfo { hasNextPage endCursor } } }",
                            {"i": {"organizationId": org, "filter": {"channelIds": sorted(channels), "status": list(STATUS), "startDate": since}, "sort": [{"field": "dueAt", "direction": "asc"}]}})["posts"]
            out += [e["node"] for e in d["edges"]]
            if not d["pageInfo"]["hasNextPage"]:
                return out
            cur = d["pageInfo"]["endCursor"]
    return out


def sync(ws):
    """Read Buffer's queue for the channels connected to this workspace. Returns how many posts it holds."""
    groups = {}
    with session() as s:
        for a in s.scalars(select(Account).where(Account.workspace_id == ws, Account.provider == "buffer", Account.status != "revoked")):
            try:
                k = (security.decrypt(a.secret), a.meta["org"])
            except (ValueError, KeyError):
                continue
            groups.setdefault(k, {})[a.meta["channel_id"]] = a.platform
    if not groups:
        return None
    rows, plats, err = [], set(), ""
    try:
        for (key, org), ch in groups.items():
            for p in _fetch(key, org, ch):
                if not p.get("dueAt") or p.get("via") == "network" or p["channelId"] not in ch or p["status"] not in STATUS:
                    continue
                a = (p.get("assets") or [{}])[0]
                rows.append(dict(source="buffer", remote_id=p["id"], platform=ch[p["channelId"]], at=datetime.fromisoformat(p["dueAt"].replace("Z", "+00:00")), status=STATUS[p["status"]],
                                 title=_first(p["text"]), text=p["text"] or "", thumb=_thumb(a.get("thumbnail")), kind=a.get("type") or "", url=_link(p.get("externalLink")), error=((p.get("error") or {}).get("message") or "")[:500]))
            plats |= set(ch.values())
    except (publish.Refused, publish.Retry, publish.Unknown) as e:
        err = str(e)
    except (httpx.HTTPError, KeyError, TypeError, ValueError) as e:
        err = f"Couldn't read Buffer's schedule ({type(e).__name__})."
    if err:
        with session() as s:
            _state(s, ws, error=err)
        raise HTTPException(502, err)
    with session() as s:
        ours = set(s.scalars(select(Variant.remote_id).where(Variant.remote_id != "")))  # sent by the studio, so already on the calendar
        rows = [r for r in rows if r["remote_id"] not in ours]
        have, keep = _put(s, ws, rows), {r["remote_id"] for r in rows}
        for (src, rid, pl), b in have.items():
            if src == "buffer" and pl in plats and rid not in keep and (b.at > now() - BACK + timedelta(days=1) or rid in ours):
                s.delete(b)  # moved to drafts or deleted in Buffer
        _state(s, ws, error="", checked=now().isoformat(), platforms=sorted(plats))
    return len(rows)


def changed(s, ws, gone=""):
    """A Buffer account was added or removed: read again soon, and don't keep showing a queue that can't be read any more."""
    live = [p for p in state(s, ws).get("platforms", []) if p != gone]
    if gone and gone not in live and gone in state(s, ws).get("platforms", []):
        for b in s.scalars(select(Booked).where(Booked.workspace_id == ws, Booked.source == "buffer", Booked.platform == gone)):
            s.delete(b)
    _state(s, ws, tried=False, platforms=live, error="")


def sync_all(new=False):
    """Every workspace with Buffer, or only the ones that were just connected."""
    with session() as s:
        ids = set(s.scalars(select(Account.workspace_id).where(Account.provider == "buffer", Account.status != "revoked")))
        if new:
            ids = {w for w in ids if not state(s, w).get("tried")}
        for w in ids:
            _state(s, w, tried=True)
    for w in ids:
        try:
            sync(w)
        except HTTPException as e:
            log.warning("booked posts: %s", e.detail)


def view(b):
    return {"id": b.id, "source": b.source, "platform": b.platform, "label": P[b.platform]["label"], "at": b.at.isoformat(), "status": b.status, "title": b.title, "text": b.text,
            "thumb": b.thumb, "kind": b.kind, "url": b.url, "error": b.error}


def grouped(rows):
    """The same post on several platforms at one time is one entry on the calendar."""
    out = {}
    for b in rows:
        v = view(b)
        k = (v["at"], _key(b.title))
        g = out.setdefault(k, {"key": f"b{b.id}", "at": v["at"], "title": b.title, "items": []})
        g["items"].append(v)
    for g in out.values():
        st = {i["status"] for i in g["items"]}
        g["status"] = "failed" if "failed" in st else "scheduled" if "scheduled" in st else "published"
    return sorted(out.values(), key=lambda g: g["at"])


def _key(t):
    """Captions differ a little per platform; the opening words tell them apart well enough."""
    w = "".join(ch if ch.isalnum() else " " for ch in t.lower()).split()
    return " ".join(w[:3])
