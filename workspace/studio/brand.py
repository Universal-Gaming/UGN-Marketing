"""Approved artwork: registering originals, checking they are untouched, and fair partner layouts."""
import hashlib
import math
from pathlib import Path

from fastapi import HTTPException
from PIL import Image, ImageChops
from sqlalchemy import select

from . import config
from .models import Asset, Partner

Image.MAX_IMAGE_PIXELS = 80_000_000


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while b := f.read(1 << 20):
            h.update(b)
    return h.hexdigest()


def visible_box(im: Image.Image):
    """Where the artwork is, as fractions of the canvas. Ignores transparent or flat borders."""
    if im.mode in ("RGBA", "LA", "P"):
        a = im.convert("RGBA").getchannel("A").point(lambda v: 255 if v > 40 else 0)
        box = a.getbbox()
        if box and box != (0, 0, *im.size):
            return [box[0] / im.width, box[1] / im.height, box[2] / im.width, box[3] / im.height]
    rgb = im.convert("RGB")
    flat = Image.new("RGB", rgb.size, rgb.getpixel((0, 0)))
    d = ImageChops.difference(rgb, flat).convert("L").point(lambda v: 255 if v > 24 else 0)
    box = d.getbbox() or (0, 0, *im.size)
    return [box[0] / im.width, box[1] / im.height, box[2] / im.width, box[3] / im.height]


def register(s, src: Path, partner_id, name, kind="logo", status="pending", filename=None, **kw):
    """Copy the original, byte for byte, into the registry as the next version."""
    digest = sha(src)
    with Image.open(src) as im:
        fmt, size, box = im.format, im.size, visible_box(im)
    ext = {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp"}.get(fmt)
    if not ext:
        raise HTTPException(400, "Logos need to be PNG, JPG or WebP.")
    prev = s.scalars(select(Asset).where(Asset.partner_id == partner_id, Asset.kind == kind)).all()
    dest = config.BRAND / f"{digest}{ext}"
    if not dest.exists():
        dest.write_bytes(src.read_bytes())
    a = Asset(partner_id=partner_id, name=name, kind=kind, status=status, source_filename=filename or src.name,
              path=dest.name, mime=Image.MIME[fmt], width=size[0], height=size[1], sha256=digest, bbox=box,
              version=max([p.version for p in prev], default=0) + 1, **kw)
    s.add(a)
    s.flush()
    return a


def intact(a: Asset) -> bool:
    p = config.BRAND / a.path if a.path else None
    return bool(p and p.exists() and sha(p) == a.sha256)


def roster(s):
    """Current partners in the documented neutral order: alphabetical by name."""
    return sorted(s.scalars(select(Partner).where(Partner.status == "active")), key=lambda p: p.name.lower())


def current_logo(s, partner_id):
    q = select(Asset).where(Asset.kind == "logo", Asset.status == "approved")
    q = q.where(Asset.partner_id.is_(None)) if partner_id is None else q.where(Asset.partner_id == partner_id)
    return s.scalar(q.order_by(Asset.version.desc()).limit(1))


def strip_logos(s):
    """(logos, names of partners with no approved logo)"""
    logos, missing = [], []
    for p in roster(s):
        a = current_logo(s, p.id)
        if a:
            logos.append(a)
        else:
            missing.append(p.name)
    return logos, missing


def _fit(tw, th, a):
    """Biggest whole-artwork size inside a tile, uncropped, and the visible part's area at that size."""
    k = min(tw / a.width, th / a.height)
    b = a.bbox or [0, 0, 1, 1]
    return k, (b[2] - b[0]) * a.width * k * (b[3] - b[1]) * a.height * k


def strip_layout(w, h, logos):
    """Equal tiles in as many rows as fit best. Wide and tall logos are then evened out so none looks much bigger."""
    n = len(logos)
    if not n or w <= 0 or h <= 0:
        return []
    best = None
    for cols in range(1, n + 1):
        rows = math.ceil(n / cols)
        gap = 0.03 * min(w / cols, h / rows) + 2
        tw, th = (w - gap * (cols - 1)) / cols, (h - gap * (rows - 1)) / rows
        if tw <= 4 or th <= 4:
            continue
        score = min(_fit(tw * .9, th * .9, a)[1] for a in logos)
        if best is None or score > best[0]:
            best = (score, cols, rows, gap, tw, th)
    if not best:
        return []
    _, cols, rows, gap, tw, th = best
    pad = 0.05
    iw, ih = tw * (1 - 2 * pad), th * (1 - 2 * pad)
    areas = [_fit(iw, ih, a)[1] for a in logos]
    cap = min(areas) * 1.6
    out = []
    for i, a in enumerate(logos):
        r, c = divmod(i, cols)
        in_row = min(cols, n - r * cols)
        x = c * (tw + gap) + (w - in_row * tw - (in_row - 1) * gap) / 2
        y = r * (th + gap)
        k = _fit(iw, ih, a)[0] * min(1, math.sqrt(cap / areas[i]))
        lw, lh = a.width * k, a.height * k
        b = a.bbox or [0, 0, 1, 1]
        out.append(dict(asset_id=a.id, partner_id=a.partner_id, background=a.background,
                        tile=[x, y, tw, th], logo=[x + (tw - lw) / 2, y + (th - lh) / 2, lw, lh],
                        visible=[(b[2] - b[0]) * lw, (b[3] - b[1]) * lh]))
    return out
