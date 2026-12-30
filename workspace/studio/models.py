from sqlalchemy import JSON, Boolean, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column as C

from .db import UTC, Base, now


def pk():
    return C(Integer, primary_key=True)


def fk(t, null=False, on="CASCADE"):
    return C(ForeignKey(f"{t}.id", ondelete=on), nullable=null, index=True)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = pk()
    username: Mapped[str] = C(String(60), unique=True)
    name: Mapped[str] = C(String(120))
    pw: Mapped[str] = C(String(300))
    is_super: Mapped[bool] = C(Boolean, default=False)
    active: Mapped[bool] = C(Boolean, default=True)
    tz: Mapped[str] = C(String(60), default="Australia/Sydney")
    created = C(UTC, default=now)


class Login(Base):
    __tablename__ = "sessions"
    token: Mapped[str] = C(String(64), primary_key=True)  # sha256 of the cookie, never the cookie itself
    user_id: Mapped[int] = fk("users")
    csrf: Mapped[str] = C(String(64))
    expires = C(UTC)


class Partner(Base):
    __tablename__ = "partners"
    id: Mapped[int] = pk()
    slug: Mapped[str] = C(String(60), unique=True)
    name: Mapped[str] = C(String(120))
    aliases = C(JSON, default=list)
    description: Mapped[str] = C(Text, default="")
    website: Mapped[str] = C(String(300), default="")
    discord: Mapped[str] = C(String(300), default="")
    location: Mapped[str] = C(String(120), default="")
    contact: Mapped[str] = C(Text, default="")  # private: only people who manage partners see it
    approvers: Mapped[str] = C(Text, default="")
    status: Mapped[str] = C(String(20), default="pending")  # pending | active | left
    joined: Mapped[str] = C(String(10), default="")


class Workspace(Base):
    __tablename__ = "workspaces"
    id: Mapped[int] = pk()
    slug: Mapped[str] = C(String(60), unique=True)
    name: Mapped[str] = C(String(120))
    kind: Mapped[str] = C(String(20))  # network | partner | affiliate
    partner_id = fk("partners", True, "SET NULL")
    color: Mapped[str] = C(String(9), default="#a34dff")
    voice = C(JSON, default=dict)


class Member(Base):
    __tablename__ = "members"
    __table_args__ = (UniqueConstraint("user_id", "workspace_id"),)
    id: Mapped[int] = pk()
    user_id: Mapped[int] = fk("users")
    workspace_id: Mapped[int] = fk("workspaces")
    role: Mapped[str] = C(String(30))


class Asset(Base):
    """Approved brand artwork. The file is the untouched original."""
    __tablename__ = "assets"
    id: Mapped[int] = pk()
    partner_id = fk("partners", True)  # empty = FBNC's own
    name: Mapped[str] = C(String(160))
    kind: Mapped[str] = C(String(20))  # logo | mascot | font
    source_filename: Mapped[str] = C(String(260))
    path: Mapped[str] = C(String(300), default="")
    mime: Mapped[str] = C(String(60), default="")
    width: Mapped[int] = C(Integer, default=0)
    height: Mapped[int] = C(Integer, default=0)
    version: Mapped[int] = C(Integer, default=1)
    sha256: Mapped[str] = C(String(64), default="")
    status: Mapped[str] = C(String(20), default="pending")  # pending | approved | retired | missing
    usage: Mapped[str] = C(Text, default="")
    background: Mapped[str] = C(String(9), default="#000000")
    min_px: Mapped[int] = C(Integer, default=120)
    restrictions: Mapped[str] = C(Text, default="")
    bbox = C(JSON, default=list)  # where the visible artwork sits, as fractions; used only to balance sizes
    created = C(UTC, default=now)


class Campaign(Base):
    __tablename__ = "campaigns"
    id: Mapped[int] = pk()
    workspace_id: Mapped[int] = fk("workspaces")
    name: Mapped[str] = C(String(160))
    kind: Mapped[str] = C(String(20))
    objective: Mapped[str] = C(String(120), default="")
    description: Mapped[str] = C(Text, default="")
    audience: Mapped[str] = C(Text, default="")
    messaging: Mapped[str] = C(Text, default="")
    start: Mapped[str] = C(String(10), default="")
    end: Mapped[str] = C(String(10), default="")
    platforms = C(JSON, default=list)
    targets = C(JSON, default=dict)
    notes: Mapped[str] = C(Text, default="")
    status: Mapped[str] = C(String(20), default="active")  # active | paused | done | archived
    created = C(UTC, default=now)


class Media(Base):
    __tablename__ = "media"
    id: Mapped[int] = pk()
    workspace_id: Mapped[int] = fk("workspaces")
    campaign_id = fk("campaigns", True, "SET NULL")
    folder: Mapped[str] = C(String(120), default="")
    kind: Mapped[str] = C(String(20))  # image | video | audio | subtitle
    name: Mapped[str] = C(String(260))
    path: Mapped[str] = C(String(300))
    preview: Mapped[str] = C(String(300), default="")
    mime: Mapped[str] = C(String(60))
    size: Mapped[int] = C(Integer, default=0)
    width: Mapped[int] = C(Integer, default=0)
    height: Mapped[int] = C(Integer, default=0)
    duration: Mapped[float] = C(Float, default=0)
    sha256: Mapped[str] = C(String(64), index=True)
    tags = C(JSON, default=list)
    licence: Mapped[str] = C(Text, default="")
    alt: Mapped[str] = C(Text, default="")
    origin: Mapped[str] = C(String(20), default="upload")  # upload | design | video
    parent_id = fk("media", True, "SET NULL")
    # What a person (or the designer) says is visible: {"logos": [partner ids], "fbnc": bool, "assets": {...}, "by": user id}
    shown = C(JSON, nullable=True)
    archived: Mapped[bool] = C(Boolean, default=False)
    created_by = fk("users", True, "SET NULL")
    created = C(UTC, default=now)


class Design(Base):
    __tablename__ = "designs"
    id: Mapped[int] = pk()
    workspace_id = fk("workspaces", True)  # empty = shared template
    campaign_id = fk("campaigns", True, "SET NULL")
    name: Mapped[str] = C(String(160))
    category: Mapped[str] = C(String(80), default="")
    is_template: Mapped[bool] = C(Boolean, default=False)
    width: Mapped[int] = C(Integer)
    height: Mapped[int] = C(Integer)
    doc = C(JSON)
    rev: Mapped[int] = C(Integer, default=1)
    updated = C(UTC, default=now, onupdate=now)


class Post(Base):
    __tablename__ = "posts"
    __table_args__ = (Index("ix_posts_ws_when", "workspace_id", "scheduled_at"),)
    id: Mapped[int] = pk()
    workspace_id: Mapped[int] = fk("workspaces")
    campaign_id = fk("campaigns", True, "SET NULL")
    partner_id = fk("partners", True, "SET NULL")
    title: Mapped[str] = C(String(200))
    kind: Mapped[str] = C(String(20), default="")  # used when there is no campaign
    content_type: Mapped[str] = C(String(40), default="post")
    body: Mapped[str] = C(Text, default="")
    link: Mapped[str] = C(String(600), default="")
    media = C(JSON, default=list)
    status: Mapped[str] = C(String(20), default="draft", index=True)
    scheduled_at = C(UTC, nullable=True)
    deadline: Mapped[str] = C(String(10), default="")
    notes: Mapped[str] = C(Text, default="")
    assignee_id = fk("users", True, "SET NULL")
    created_by = fk("users", True, "SET NULL")
    rev: Mapped[int] = C(Integer, default=1)
    approved_rev = C(Integer, nullable=True)
    facts_rev = C(Integer, nullable=True)
    compliance = C(JSON, nullable=True)
    created = C(UTC, default=now)
    updated = C(UTC, default=now, onupdate=now)


class Variant(Base):
    __tablename__ = "variants"
    __table_args__ = (UniqueConstraint("post_id", "platform"),)
    id: Mapped[int] = pk()
    post_id: Mapped[int] = fk("posts")
    platform: Mapped[str] = C(String(20))
    account_id = fk("accounts", True, "SET NULL")
    title: Mapped[str] = C(String(200), default="")
    caption: Mapped[str] = C(Text, default="")
    hashtags: Mapped[str] = C(Text, default="")
    media = C(JSON, nullable=True)  # None = same as the post
    status: Mapped[str] = C(String(20), default="draft")
    # draft | queued | ready (post by hand) | publishing | published | failed | unknown | missed | cancelled
    how: Mapped[str] = C(String(10), default="")  # auto | manual, set when it is published
    remote_id: Mapped[str] = C(String(120), default="")
    url: Mapped[str] = C(String(600), default="")
    published_at = C(UTC, nullable=True)
    error: Mapped[str] = C(Text, default="")
    notes: Mapped[str] = C(Text, default="")


class Revision(Base):
    __tablename__ = "revisions"
    id: Mapped[int] = pk()
    post_id: Mapped[int] = fk("posts")
    rev: Mapped[int] = C(Integer)
    user_id = fk("users", True, "SET NULL")
    snapshot = C(JSON)
    at = C(UTC, default=now)


class Decision(Base):
    """Approvals, rejections, change requests and comments on a post."""
    __tablename__ = "decisions"
    id: Mapped[int] = pk()
    post_id: Mapped[int] = fk("posts")
    rev: Mapped[int] = C(Integer)
    user_id = fk("users", True, "SET NULL")
    kind: Mapped[str] = C(String(20))
    note: Mapped[str] = C(Text, default="")
    checks = C(JSON, nullable=True)
    at = C(UTC, default=now)


class Account(Base):
    __tablename__ = "accounts"
    id: Mapped[int] = pk()
    workspace_id: Mapped[int] = fk("workspaces")
    platform: Mapped[str] = C(String(20))
    provider: Mapped[str] = C(String(20))  # manual | discord | buffer
    name: Mapped[str] = C(String(160))
    profile_url: Mapped[str] = C(String(300), default="")
    secret: Mapped[str] = C(Text, default="")  # encrypted
    meta = C(JSON, default=dict)
    status: Mapped[str] = C(String(20), default="manual")  # manual | untested | ok | error | revoked
    last_ok = C(UTC, nullable=True)
    last_error: Mapped[str] = C(Text, default="")


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (Index("ix_jobs_pick", "queue", "status", "run_at"),)
    id: Mapped[int] = pk()
    queue: Mapped[str] = C(String(20))  # video | publish
    workspace_id: Mapped[int] = fk("workspaces")
    label: Mapped[str] = C(String(260), default="")
    key = C(String(120), unique=True, nullable=True)  # stops the same thing being queued twice
    status: Mapped[str] = C(String(20), default="queued")
    # queued | running | sending | done | failed | cancelled | unknown
    progress: Mapped[float] = C(Float, default=0)
    payload = C(JSON, default=dict)
    result = C(JSON, nullable=True)
    error: Mapped[str] = C(Text, default="")
    attempts: Mapped[int] = C(Integer, default=0)
    run_at = C(UTC, default=now)
    beat = C(UTC, nullable=True)
    user_id = fk("users", True, "SET NULL")
    created = C(UTC, default=now)


class Link(Base):
    __tablename__ = "links"
    id: Mapped[int] = pk()
    workspace_id: Mapped[int] = fk("workspaces")
    slug: Mapped[str] = C(String(60), unique=True)
    dest: Mapped[str] = C(String(900))
    kind: Mapped[str] = C(String(20))  # website | discord
    label: Mapped[str] = C(String(160), default="")
    campaign_id = fk("campaigns", True, "SET NULL")
    partner_id = fk("partners", True, "SET NULL")
    post_id = fk("posts", True, "SET NULL")
    platform: Mapped[str] = C(String(20), default="")
    active: Mapped[bool] = C(Boolean, default=True)
    created = C(UTC, default=now)


class Clicks(Base):
    """Daily totals only. Nothing about the person who clicked is stored."""
    __tablename__ = "clicks"
    __table_args__ = (UniqueConstraint("link_id", "day"),)
    id: Mapped[int] = pk()
    link_id: Mapped[int] = fk("links")
    day: Mapped[str] = C(String(10))
    count: Mapped[int] = C(Integer, default=0)
    bots: Mapped[int] = C(Integer, default=0)


class Metric(Base):
    __tablename__ = "metrics"
    __table_args__ = (Index("ix_metrics", "workspace_id", "day"),)
    id: Mapped[int] = pk()
    workspace_id: Mapped[int] = fk("workspaces")
    variant_id = fk("variants", True)
    account_id = fk("accounts", True)
    name: Mapped[str] = C(String(40))
    value: Mapped[float] = C(Float)
    day: Mapped[str] = C(String(10))
    source: Mapped[str] = C(String(20))  # manual | buffer
    at = C(UTC, default=now)


class TagGroup(Base):
    __tablename__ = "taggroups"
    id: Mapped[int] = pk()
    workspace_id: Mapped[int] = fk("workspaces")
    name: Mapped[str] = C(String(120))
    tags: Mapped[str] = C(Text)


class Knowledge(Base):
    __tablename__ = "knowledge"
    id: Mapped[int] = pk()
    title: Mapped[str] = C(String(200))
    body: Mapped[str] = C(Text)
    source: Mapped[str] = C(Text, default="")
    status: Mapped[str] = C(String(20), default="draft")  # draft | approved
    updated = C(UTC, default=now, onupdate=now)


class Notice(Base):
    __tablename__ = "notices"
    id: Mapped[int] = pk()
    user_id: Mapped[int] = fk("users")
    workspace_id = fk("workspaces", True)
    kind: Mapped[str] = C(String(30))
    text: Mapped[str] = C(Text)
    link: Mapped[str] = C(String(200), default="")
    read: Mapped[bool] = C(Boolean, default=False)
    at = C(UTC, default=now)


class Audit(Base):
    __tablename__ = "audit"
    id: Mapped[int] = pk()
    at = C(UTC, default=now, index=True)
    user_id = C(Integer, nullable=True)
    username: Mapped[str] = C(String(60), default="")
    workspace_id = C(Integer, nullable=True)
    action: Mapped[str] = C(String(60), index=True)
    target: Mapped[str] = C(String(260), default="")
    result: Mapped[str] = C(Text, default="")


class Setting(Base):
    __tablename__ = "settings"
    key: Mapped[str] = C(String(60), primary_key=True)
    value = C(JSON)


class Booked(Base):
    """A post that is already booked in Buffer or Metricool. Only ever shown here: the studio never sends or changes it."""
    __tablename__ = "booked"
    __table_args__ = (UniqueConstraint("workspace_id", "source", "remote_id", "platform"), Index("ix_booked_when", "workspace_id", "at"))
    id: Mapped[int] = pk()
    workspace_id: Mapped[int] = fk("workspaces")
    source: Mapped[str] = C(String(20))  # buffer | metricool
    remote_id: Mapped[str] = C(String(80))
    platform: Mapped[str] = C(String(20))
    at = C(UTC)
    status: Mapped[str] = C(String(20), default="scheduled")  # scheduled | published | failed
    title: Mapped[str] = C(String(200), default="")
    text: Mapped[str] = C(Text, default="")
    thumb: Mapped[str] = C(String(900), default="")
    kind: Mapped[str] = C(String(20), default="")
    url: Mapped[str] = C(String(600), default="")
    error: Mapped[str] = C(Text, default="")
    seen = C(UTC, default=now)


class AiUse(Base):
    """What each paid AI request used, so there is a running total and a monthly limit."""
    __tablename__ = "aiuse"
    id: Mapped[int] = pk()
    at = C(UTC, default=now, index=True)
    user_id = C(Integer, nullable=True)
    workspace_id = C(Integer, nullable=True)
    provider: Mapped[str] = C(String(20))
    model: Mapped[str] = C(String(80))
    task: Mapped[str] = C(String(40))
    tokens_in: Mapped[int] = C(Integer, default=0)
    tokens_out: Mapped[int] = C(Integer, default=0)
    usd: Mapped[float] = C(Float, default=0)
