from datetime import timedelta
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, select

from .. import config, security
from ..core import COOKIE, ROLES, Ctx, audit, check_tz, ctx, db
from ..db import now
from ..models import Login, Notice, User, Workspace

r = APIRouter()


class Creds(BaseModel):
    username: str = Field(max_length=60)
    password: str = Field(max_length=200)


class Setup(Creds):
    name: str = Field(min_length=1, max_length=120)
    code: str = ""
    workspace_name: str = Field("My community", min_length=1, max_length=100)


def strong(pw):
    if len(pw) < 10:
        raise HTTPException(400, "Use a password with at least 10 characters.")
    return pw


def open_session(s, resp, u):
    tok = secrets.token_urlsafe(32)
    s.add(Login(token=security.token_hash(tok), user_id=u.id, csrf=secrets.token_urlsafe(24), expires=now() + timedelta(hours=config.SESSION_HOURS)))
    resp.set_cookie(COOKIE, tok, max_age=config.SESSION_HOURS * 3600, httponly=True, samesite="lax", secure=config.SECURE_COOKIES, path="/")


def same_origin(req: Request):
    """Sign-in has no token yet, so refuse requests that come from another website."""
    o = req.headers.get("origin")
    if o and o.split("://")[-1] != req.headers.get("host") and o != config.PUBLIC_URL:
        raise HTTPException(403, "That request came from another site.")


@r.get("/state")
def state(s=Depends(db)):
    return {"setup": s.scalar(select(User.id).limit(1)) is None}


@r.post("/setup", dependencies=[Depends(same_origin)])
def setup(b: Setup, resp: Response, s=Depends(db)):
    if s.scalar(select(User.id).limit(1)):
        raise HTTPException(409, "The studio is already set up. Sign in instead.")
    want = (config.DATA / "setup-code.txt").read_text().strip()
    if not secrets.compare_digest(b.code.strip().upper(), want):
        raise HTTPException(403, "That setup code isn't right. It is shown in the studio's window and in data/setup-code.txt.")
    if len(b.username.strip()) < 3:
        raise HTTPException(400, "Use a username with at least 3 characters.")
    w = s.scalar(select(Workspace).where(Workspace.kind == "network"))
    if w:
        w.name = b.workspace_name.strip() or "My community"
        w.voice = {**(w.voice or {}), "full_name": w.name}
    u = User(username=b.username.strip().lower(), name=b.name.strip(), pw=security.hash_password(strong(b.password)), is_super=True)
    s.add(u)
    s.flush()
    audit(s, "user.setup", u.username, user=u)
    open_session(s, resp, u)
    (config.DATA / "setup-code.txt").unlink(missing_ok=True)
    return {"ok": True}


@r.post("/login", dependencies=[Depends(same_origin)])
def login(b: Creds, req: Request, resp: Response, s=Depends(db)):
    name, ip = b.username.strip().lower(), req.client.host if req.client else "?"
    if security.login_user.blocked(name) or security.login_ip.blocked(ip):
        raise HTTPException(429, "Too many tries. Wait 15 minutes and try again.")
    u = s.scalar(select(User).where(User.username == name))
    ok = security.check_password(b.password, u.pw if u else security.DUMMY)
    if not (u and ok and u.active):
        security.login_user.add(name), security.login_ip.add(ip)
        audit(s, "user.login_failed", name)
        s.commit()
        raise HTTPException(401, "That username and password don't match.")
    security.login_user.clear(name)
    audit(s, "user.login", name, user=u)
    open_session(s, resp, u)
    return {"ok": True}


@r.post("/logout")
def logout(resp: Response, c: Ctx = Depends(ctx)):
    c.s.delete(c.login)
    c.audit("user.logout", c.user.username)
    resp.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@r.get("/me")
def me(c: Ctx = Depends(ctx)):
    ws = []
    for w in c.s.scalars(select(Workspace).order_by(Workspace.id)):
        caps = c.caps(w.id)
        if caps:
            ws.append({"id": w.id, "slug": w.slug, "name": w.name, "kind": w.kind, "color": w.color, "partner_id": w.partner_id, "caps": sorted(caps),
                       "role": "Super Administrator" if c.user.is_super else ROLES[c.roles[w.id]][0]})
    return {"id": c.user.id, "username": c.user.username, "name": c.user.name, "tz": c.user.tz, "is_super": c.user.is_super, "csrf": c.login.csrf,
            "workspaces": ws, "public_url": config.PUBLIC_URL,
            "unread": len(c.s.scalars(select(Notice.id).where(Notice.user_id == c.user.id, Notice.read.is_(False))).all())}


class Me(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=120)
    tz: str | None = None
    old_password: str = ""
    password: str | None = Field(None, max_length=200)


@r.patch("/me")
def edit_me(b: Me, c: Ctx = Depends(ctx)):
    if b.name:
        c.user.name = b.name
    if b.tz:
        c.user.tz = check_tz(b.tz)
    if b.password:
        if not security.check_password(b.old_password, c.user.pw):
            raise HTTPException(403, "Your current password isn't right.")
        c.user.pw = security.hash_password(strong(b.password))
        c.s.execute(delete(Login).where(Login.user_id == c.user.id, Login.token != c.login.token))
        c.audit("user.password", c.user.username)
    return {"ok": True}


@r.get("/notices")
def notices(c: Ctx = Depends(ctx)):
    from ..core import row
    return [row(n) for n in c.s.scalars(select(Notice).where(Notice.user_id == c.user.id).order_by(Notice.id.desc()).limit(60))]


@r.post("/notices/read")
def read_all(c: Ctx = Depends(ctx)):
    for n in c.s.scalars(select(Notice).where(Notice.user_id == c.user.id, Notice.read.is_(False))):
        n.read = True
    return {"ok": True}
