"""Shared helpers: who is asking, what they may do, audit trail, notifications, settings."""
import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select

from . import security
from .db import Session, now
from .models import Audit, Login, Member, Notice, Setting, User, Workspace

COOKIE = "studio_session"

CAPS = {
    "view", "create", "campaign", "review", "network_review", "publish", "analytics",
    "partners", "brand", "accounts",
}
ROLES = {
    "network_admin": ("Workspace Administrator", CAPS),
    "partner_admin": ("Partner Administrator", {"view", "create", "campaign", "review", "publish", "analytics", "accounts"}),
    "manager": ("Marketing Manager", {"view", "create", "campaign", "analytics"}),
    "creator": ("Content Creator", {"view", "create"}),
    "reviewer": ("Reviewer", {"view", "review"}),
    "publisher": ("Publisher", {"view", "publish"}),
    "analyst": ("Analyst", {"view", "analytics"}),
    "viewer": ("Viewer", {"view"}),
}
# Capabilities that reach across the whole network only count when held in the network workspace.
NETWORK_ONLY = {"partners", "brand", "network_review"}


def db():
    s = Session()
    try:
        yield s
        s.commit()
    except BaseException:
        s.rollback()
        raise
    finally:
        s.close()


class Ctx:
    """The signed-in person for one request."""

    def __init__(self, s, user, login):
        self.s, self.user, self.login = s, user, login
        self._roles = None

    @property
    def roles(self):
        if self._roles is None:
            self._roles = dict(self.s.execute(
                select(Member.workspace_id, Member.role).where(Member.user_id == self.user.id)).all())
        return self._roles

    def caps(self, ws_id):
        ws = self.s.get(Workspace, ws_id)
        if not ws:
            return set()
        if self.user.is_super:
            c = set(CAPS)
        else:
            c = set(ROLES.get(self.roles.get(ws_id), ("", set()))[1])
        if ws.kind != "network":
            c -= NETWORK_ONLY
        return c

    def can(self, ws_id, cap):
        return cap in self.caps(ws_id)

    def need(self, ws_id, cap):
        # Someone with no access at all gets "not found", so they can't learn what exists elsewhere.
        caps = self.caps(ws_id)
        if not caps:
            raise HTTPException(404, "Not found")
        if cap not in caps:
            raise HTTPException(403, "Your role doesn't allow this.")

    def network(self):
        return self.s.scalar(select(Workspace).where(Workspace.kind == "network"))

    def need_network(self, cap):
        w = self.network()
        if not w or not self.can(w.id, cap):
            raise HTTPException(403, "Only workspace administrators can do this.")

    def need_super(self):
        if not self.user.is_super:
            raise HTTPException(403, "Only a super administrator can do this.")

    def fetch(self, model, id_, cap="view"):
        """Load a row and check the person may use it in its workspace."""
        o = self.s.get(model, id_) if isinstance(id_, int) else None
        if not o:
            raise HTTPException(404, "Not found")
        self.need(o.workspace_id, cap)
        return o

    def audit(self, action, target="", result="", ws=None):
        audit(self.s, action, target, result, ws, self.user)


def ctx(request: Request, s=Depends(db)) -> Ctx:
    tok = request.cookies.get(COOKIE)
    row = s.get(Login, security.token_hash(tok)) if tok else None
    if not row or row.expires < now():
        raise HTTPException(401, "Please sign in.")
    u = s.get(User, row.user_id)
    if not u or not u.active:
        raise HTTPException(401, "Please sign in.")
    if request.method not in ("GET", "HEAD") and request.headers.get("x-csrf") != row.csrf:
        raise HTTPException(403, "This page is out of date. Reload it and try again.")
    return Ctx(s, u, row)


def audit(s, action, target="", result="", ws=None, user=None):
    s.add(Audit(action=action, target=str(target)[:260], result=str(result)[:2000], workspace_id=ws,
                user_id=user.id if user else None, username=user.username if user else "system"))


def people_with(s, ws_id, cap):
    out = set(s.scalars(select(User.id).where(User.is_super, User.active)))
    for uid, role in s.execute(select(Member.user_id, Member.role).join(User, User.id == Member.user_id)
                               .where(Member.workspace_id == ws_id, User.active)):
        if cap in ROLES.get(role, ("", set()))[1]:
            out.add(uid)
    return out


def notify(s, ws_id, cap, kind, text, link="", also=()):
    """Tell everyone who can act on it, once: an unread copy of the same notice isn't repeated."""
    for uid in people_with(s, ws_id, cap) | {a for a in also if a}:
        if not s.scalar(select(Notice.id).where(Notice.user_id == uid, Notice.text == text, Notice.read.is_(False))):
            s.add(Notice(user_id=uid, workspace_id=ws_id, kind=kind, text=text, link=link))


DEFAULTS = {
    "allow_self_approval": True,
    "late_minutes": 60,
    "approved_hosts": ["youtube.com", "www.youtube.com", "youtu.be",
                       "tiktok.com", "www.tiktok.com", "instagram.com", "www.instagram.com", "x.com",
                       "facebook.com", "www.facebook.com"],
    "allowed_credits": [],
}


def setting(s, key):
    r = s.get(Setting, key)
    d = DEFAULTS[key]
    if r and isinstance(d, dict):
        return {**d, **r.value}  # settings added by a newer version keep their defaults
    return r.value if r else d


def put_setting(s, key, value):
    if key not in DEFAULTS:
        raise HTTPException(400, "Unknown setting")
    r = s.get(Setting, key)
    if r:
        r.value = value
    else:
        s.add(Setting(key=key, value=value))


def row(o, *skip):
    d = {}
    for c in o.__table__.columns:
        if c.key in skip:
            continue
        v = getattr(o, c.key)
        d[c.key] = v.isoformat() if isinstance(v, datetime) else v
    return d


def slugify(t):
    return re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-")[:50] or "item"


def check_tz(t):
    try:
        ZoneInfo(t)
    except Exception:
        raise HTTPException(400, f"“{t}” isn't a time zone.")
    return t


def parse_when(v):
    """An ISO time with an offset, so daylight saving is settled by whoever wrote it."""
    if not v:
        return None
    try:
        d = datetime.fromisoformat(v.replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(400, "That date and time can't be read.")
    if d.tzinfo is None:
        raise HTTPException(400, "The time needs a time zone.")
    return d.astimezone(timezone.utc)


def day(v):
    if not v:
        return ""
    try:
        return datetime.strptime(v, "%Y-%m-%d").strftime("%Y-%m-%d")
    except ValueError:
        raise HTTPException(400, "Dates need to look like 2027-01-31.")
