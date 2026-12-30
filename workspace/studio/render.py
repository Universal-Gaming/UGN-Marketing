"""Turns an editable design into a finished picture, on the server, so what is checked is what is exported."""
import io
import math
from functools import lru_cache

import segno
from fastapi import HTTPException
from PIL import Image, ImageChops, ImageColor, ImageDraw, ImageFilter, ImageFont

from . import brand, config
from .models import Asset, Link, Media, Partner

FONTS = {k: (config.ROOT / "web/dist/fonts" if (config.ROOT / "web/dist/fonts").exists() else config.ROOT / "web/public/fonts") / f"{k}.ttf" for k in ("sora700", "sora800", "inter400", "inter600")}
BRAND_GRADIENT = ["#52d6df", "#6c9eff", "#9c7cff"]
TYPES = {"text", "rect", "ellipse", "image", "logo", "strip", "qr"}


@lru_cache(256)
def font(name, size):
    return ImageFont.truetype(str(FONTS.get(name, FONTS["sora700"])), max(4, round(size)))


def colour(c, default="#ffffff"):
    try:
        v = ImageColor.getrgb(c)
        return v if len(v) == 4 else (*v, 255)
    except (ValueError, AttributeError):
        return (*ImageColor.getrgb(default), 255)


def gradient(w, h, colors, angle=0):
    """Straight gradient; 0 runs left to right, 90 top to bottom."""
    w, h = max(1, round(w)), max(1, round(h))
    cs = [colour(c) for c in colors] or [(0, 0, 0, 255)]
    if len(cs) == 1:
        return Image.new("RGBA", (w, h), cs[0])
    r = math.radians(angle)
    span = abs(w * math.cos(r)) + abs(h * math.sin(r))
    n = 512
    line = Image.new("RGBA", (n, 1))
    for i in range(n):
        t = i / (n - 1) * (len(cs) - 1)
        a, f = min(int(t), len(cs) - 2), t - min(int(t), len(cs) - 2)
        line.putpixel((i, 0), tuple(round(p + (q - p) * f) for p, q in zip(cs[a], cs[a + 1])))
    k = n / max(span, 1)
    ca, sa = math.cos(r), math.sin(r)
    return _grad(line, w, h, ca, sa, k, n)


def _grad(line, w, h, ca, sa, k, n):
    big = line.resize((n, 3))
    # clamp by padding both ends, since AFFINE leaves outside pixels empty
    pad = Image.new("RGBA", (n + 8, 3))
    pad.paste(line.crop((0, 0, 1, 1)).resize((4, 3)), (0, 0))
    pad.paste(big, (4, 0))
    pad.paste(line.crop((n - 1, 0, n, 1)).resize((4, 3)), (n + 4, 0))
    c0 = 4 + n / 2 - k * (ca * w / 2 + sa * h / 2)
    return pad.transform((w, h), Image.AFFINE, (ca * k, sa * k, c0, 0, 0, 1.5), Image.BILINEAR)


def wrap(text, f, width):
    out = []
    for para in text.split("\n"):
        cur = ""
        for word in para.split(" "):
            t = f"{cur} {word}" if cur else word
            if cur and f.getlength(t) > width:
                out.append(cur)
                cur = word
            else:
                cur = t
        out.append(cur)
    return out


def _num(v, lo, hi, d=0.0):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return d
    return min(hi, max(lo, v)) if math.isfinite(v) else d


def clean(doc, w, h):
    """Keep only known fields with sane values, whatever the browser sent."""
    if not isinstance(doc, dict):
        raise HTTPException(400, "That design can't be read.")
    layers = doc.get("layers") or []
    if not isinstance(layers, list) or len(layers) > 80:
        raise HTTPException(400, "A design can have up to 80 layers.")
    bg = doc.get("bg") or {}
    out = {"bg": {"colors": [str(c)[:9] for c in (bg.get("colors") or ["#0b0812"])][:4], "angle": _num(bg.get("angle"), 0, 360)}, "layers": []}
    for i, l in enumerate(layers):
        if not isinstance(l, dict) or l.get("type") not in TYPES:
            raise HTTPException(400, "The design has a layer this version doesn't know.")
        t = l["type"]
        n = {"id": str(l.get("id") or i)[:40], "type": t, "name": str(l.get("name") or t)[:80],
             "x": _num(l.get("x"), -4 * w, 5 * w), "y": _num(l.get("y"), -4 * h, 5 * h),
             "w": _num(l.get("w"), 4, 6 * w, 100), "h": _num(l.get("h"), 4, 6 * h, 100),
             "rot": 0 if t in ("logo", "strip", "qr") else _num(l.get("rot"), -360, 360),
             "opacity": _num(l.get("opacity", 1), 0, 1, 1), "locked": bool(l.get("locked"))}
        if t == "text":
            n |= {"text": str(l.get("text") or "")[:2000], "font": l.get("font") if l.get("font") in FONTS else "sora700",
                  "size": _num(l.get("size"), 6, 800, 48), "color": str(l.get("color") or "#ffffff")[:9],
                  "brand": bool(l.get("brand")), "align": l.get("align") if l.get("align") in ("left", "center", "right") else "left",
                  "lh": _num(l.get("lh"), .7, 3, 1.15), "glow": bool(l.get("glow"))}
        elif t in ("rect", "ellipse"):
            n |= {"colors": [str(c)[:9] for c in (l.get("colors") or ["#1f1a2e"])][:4], "angle": _num(l.get("angle"), 0, 360),
                  "radius": _num(l.get("radius"), 0, 2000), "stroke": str(l.get("stroke") or "")[:9], "strokeW": _num(l.get("strokeW"), 0, 100)}
        elif t == "image":
            n |= {"media_id": int(_num(l.get("media_id"), 0, 2**31)), "fit": "contain" if l.get("fit") == "contain" else "cover",
                  "fx": _num(l.get("fx", .5), 0, 1, .5), "fy": _num(l.get("fy", .5), 0, 1, .5)}
        elif t == "logo":
            n["asset_id"] = int(_num(l.get("asset_id"), 0, 2**31))
        elif t == "qr":
            n["link_id"] = int(_num(l.get("link_id"), 0, 2**31))
        out["layers"].append(n)
    return out


def open_asset(a):
    if not brand.intact(a):
        raise HTTPException(409, f"The original file for “{a.name}” is missing or has changed. Upload it again under Brand.")
    return Image.open(config.BRAND / a.path).convert("RGBA")


def _shape(l):
    w, h, ss = max(1, round(l["w"])), max(1, round(l["h"])), 3
    sm = Image.new("L", (w * ss, h * ss), 0)
    d = ImageDraw.Draw(sm)
    r = min(l.get("radius", 0), w / 2, h / 2) * ss
    box = (0, 0, w * ss - 1, h * ss - 1)
    (d.ellipse(box, 255) if l["type"] == "ellipse" else d.rounded_rectangle(box, r, 255))
    m = sm.resize((w, h), Image.LANCZOS)
    im = gradient(w, h, l["colors"], l["angle"])
    if l["stroke"] and l["strokeW"]:
        sw = l["strokeW"] * ss
        inner = Image.new("L", sm.size, 0)
        d = ImageDraw.Draw(inner)
        ib = (sw, sw, w * ss - 1 - sw, h * ss - 1 - sw)
        if ib[2] > ib[0] and ib[3] > ib[1]:
            (d.ellipse(ib, 255) if l["type"] == "ellipse" else d.rounded_rectangle(ib, max(0, r - sw), 255))
        im = Image.composite(im, Image.new("RGBA", (w, h), colour(l["stroke"])), inner.resize((w, h), Image.LANCZOS))
    im.putalpha(ImageChops.multiply(im.getchannel("A"), m))
    return im


def _text(l):
    f = font(l["font"], l["size"])
    lines = wrap(l["text"], f, l["w"])
    step = l["size"] * l["lh"]
    pad = round(l["size"] * .6)
    w, h = round(l["w"]), max(round(l["h"]), math.ceil(step * len(lines) + l["size"] * .3))
    m = Image.new("L", (w + 2 * pad, h + 2 * pad), 0)
    d = ImageDraw.Draw(m)
    asc, desc = f.getmetrics()
    for i, line in enumerate(lines):
        x = {"left": 0, "center": (w - f.getlength(line)) / 2, "right": w - f.getlength(line)}[l["align"]]
        # line box centred like the browser does it
        d.text((pad + x, pad + i * step + (step - (asc + desc)) / 2), line, 255, font=f)
    bb = m.getbbox() or (0, 0, *m.size)
    if l["brand"]:  # run the whole gradient across the words themselves
        im = Image.new("RGBA", m.size)
        im.paste(gradient(bb[2] - bb[0], bb[3] - bb[1], BRAND_GRADIENT), bb[:2])
    im = im if l["brand"] else Image.new("RGBA", m.size, colour(l["color"]))
    im.putalpha(ImageChops.multiply(im.getchannel("A"), m))
    if l["glow"]:
        g = Image.new("RGBA", m.size, (163, 77, 255, 0))
        g.putalpha(m.filter(ImageFilter.GaussianBlur(l["size"] * .22)).point(lambda v: int(v * .8)))
        g.alpha_composite(im)
        im = g
    return im, pad


def tiles(size, layout, s):
    im = Image.new("RGBA", size, (0, 0, 0, 0))
    for t in layout:
        x, y, w, h = t["tile"]
        r = min(w, h) * .06
        panel = _shape(dict(type="rect", w=w, h=h, colors=[t["background"]], angle=0, radius=r, stroke="#4a3b6e", strokeW=max(1, r / 8)))
        im.alpha_composite(panel, (round(x), round(y)))
        lx, ly, lw, lh = t["logo"]
        logo = open_asset(s.get(Asset, t["asset_id"])).resize((max(1, round(lw)), max(1, round(lh))), Image.LANCZOS)
        im.alpha_composite(logo, (round(lx), round(ly)))
    return im


def qr_image(url, px, fg="#000000", bg="#ffffff", error="m", logo=None):
    if logo:
        error = "h"
    q = segno.make(url, error=error, micro=False)
    n = q.symbol_size(border=4)[0]
    buf = io.BytesIO()
    q.save(buf, kind="png", scale=max(1, math.ceil(px / n)), border=4, dark=fg, light=bg)
    im = Image.open(buf).convert("RGBA").resize((px, px), Image.LANCZOS)
    if logo:
        k = round(px * .17)
        lg = logo.copy()
        lg.thumbnail((k, k), Image.LANCZOS)
        back = Image.new("RGBA", (k + px // 40, k + px // 40), colour(bg))
        im.paste(back, ((px - back.width) // 2, (px - back.height) // 2))
        im.alpha_composite(lg, ((px - lg.width) // 2, (px - lg.height) // 2))
    return im


def link_url(l: Link):
    return f"{config.PUBLIC_URL}/r/{l.slug}" if config.PUBLIC_URL else l.dest


def render(s, doc, w, h, ws_id):
    """Returns (picture, facts about what it shows)."""
    im = gradient(w, h, doc["bg"]["colors"], doc["bg"]["angle"]).convert("RGBA")
    logos, assets, unknown, problems, fbnc = set(), {}, [], [], False
    guarded = []  # (name, box) of official artwork, to see whether later layers cover it
    unit = min(w, h) / 1080
    for l in doc["layers"]:
        if l["opacity"] <= 0:
            continue
        t, pad = l["type"], 0
        box = (l["x"], l["y"], l["x"] + l["w"], l["y"] + l["h"])
        for name, b in guarded:
            ox = min(box[2], b[2]) - max(box[0], b[0])
            oy = min(box[3], b[3]) - max(box[1], b[1])
            if ox > 0 and oy > 0 and ox * oy > .04 * (b[2] - b[0]) * (b[3] - b[1]):
                problems.append(f"“{l['name']}” sits on top of {name}.")
        if t == "text":
            layer, pad = _text(l)
        elif t in ("rect", "ellipse"):
            layer = _shape(l)
        elif t == "image":
            m = s.get(Media, l["media_id"])
            if not m or m.workspace_id != ws_id or m.kind != "image":
                raise HTTPException(400, f"The picture in “{l['name']}” isn't in this workspace's library.")
            src = Image.open(config.MEDIA / m.path).convert("RGBA")
            tw, th = max(1, round(l["w"])), max(1, round(l["h"]))
            k = (max if l["fit"] == "cover" else min)(tw / src.width, th / src.height)
            r = src.resize((max(1, round(src.width * k)), max(1, round(src.height * k))), Image.LANCZOS)
            layer = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
            layer.paste(r, (round((tw - r.width) * l["fx"]), round((th - r.height) * l["fy"])))
            sh = m.shown
            if sh is None or sh.get("unknown"):
                unknown.append(m.name)
            if sh:
                logos |= set(sh.get("logos", []))
                fbnc = fbnc or sh.get("fbnc", False)
        elif t == "logo":
            a = s.get(Asset, l["asset_id"])
            if not a or a.kind == "font":
                raise HTTPException(400, f"“{l['name']}” isn't in the brand registry.")
            src = open_asset(a)
            k = min(l["w"] / src.width, l["h"] / src.height)
            r = src.resize((max(1, round(src.width * k)), max(1, round(src.height * k))), Image.LANCZOS)
            layer = Image.new("RGBA", (round(l["w"]), round(l["h"])), (0, 0, 0, 0))
            layer.paste(r, ((layer.width - r.width) // 2, (layer.height - r.height) // 2))
            assets[str(a.id)] = a.sha256
            b = a.bbox or [0, 0, 1, 1]
            if a.kind == "logo":
                if a.partner_id is None:
                    fbnc = True
                else:
                    logos.add(a.partner_id)
                if max((b[2] - b[0]) * r.width, (b[3] - b[1]) * r.height) < a.min_px * unit:
                    problems.append(f"{a.name} is too small to read.")
            _guard(l, box, a.name, w, h, guarded, problems)
        elif t == "strip":
            found, missing = brand.strip_logos(s)
            if missing:
                raise HTTPException(409, "No approved logo for " + ", ".join(missing) + ". Add the original under Brand first.")
            lay = brand.strip_layout(l["w"], l["h"], found)
            layer = tiles((max(1, round(l["w"])), max(1, round(l["h"]))), lay, s)
            for a, tl in zip(found, lay):
                logos.add(a.partner_id)
                assets[str(a.id)] = a.sha256
                if max(tl["visible"]) < a.min_px * unit:
                    problems.append(f"{s.get(Partner, a.partner_id).name}'s logo is too small to read. Make the partner strip bigger.")
            _guard(l, box, "the partner logos", w, h, guarded, problems)
        else:
            k = s.get(Link, l["link_id"])
            if not k or k.workspace_id != ws_id:
                raise HTTPException(400, "Choose a link for the QR code.")
            layer = qr_image(link_url(k), max(21, round(min(l["w"], l["h"]))))
            _guard(l, box, "the QR code", w, h, guarded, problems)
        if l["opacity"] < 1:
            layer.putalpha(layer.getchannel("A").point(lambda v, o=l["opacity"]: round(v * o)))
        x, y = l["x"] - pad, l["y"] - pad
        if l["rot"]:
            # turn about the layer's top-left corner, as the editor does
            r = math.radians(l["rot"])
            c, sn = math.cos(r), math.sin(r)
            pts = [(px * c - py * sn, px * sn + py * c) for px, py in
                   ((-pad, -pad), (layer.width - pad, -pad), (-pad, layer.height - pad), (layer.width - pad, layer.height - pad))]
            layer = layer.rotate(-l["rot"], Image.BICUBIC, expand=True)
            x, y = l["x"] + min(p[0] for p in pts), l["y"] + min(p[1] for p in pts)
        full = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        full.paste(layer, (round(x), round(y)))
        im.alpha_composite(full)
    shown = {"logos": sorted(logos), "fbnc": fbnc, "assets": assets, "problems": problems, "unknown": unknown,
             "text": " \n".join(l["text"] for l in doc["layers"] if l["type"] == "text" and l["opacity"] > 0)}
    return im.convert("RGB"), shown


def _guard(l, box, name, w, h, guarded, problems):
    if l["opacity"] < .9:
        problems.append(f"{name[0].upper() + name[1:]} is see-through. Set it back to full strength.")
    if box[0] < -1 or box[1] < -1 or box[2] > w + 1 or box[3] > h + 1:
        problems.append(f"{name[0].upper() + name[1:]} runs off the edge.")
    guarded.append((name, box))


def end_card(s, w, h, kind, line1="THE WHOLE WORLD", line2="IS WELCOME.", url=""):
    """Brand end card for videos: kind 'fbnc' (Brand only) or 'partners' (every current partner)."""
    logo = brand.current_logo(s, None)
    if not logo:
        raise HTTPException(409, "There is no approved brand logo.")
    side = w > 1.2 * h
    u = min(w, h) / 1080
    T = dict(rot=0, opacity=1, locked=True)
    ls = []

    def text(t, x, y, bw, size, **k):
        ls.append(dict(T, type="text", name=t, text=t, x=x, y=y, w=bw, h=size * 1.2, font="sora800", size=size,
                       color="#f3eff8", brand=False, align="center", lh=1.1, glow=False) | k)

    if kind == "partners" and side:
        left = w * .40
        ls.append(dict(T, type="logo", name="brand logo", asset_id=logo.id, x=w * .05, y=h * .07, w=left - w * .06, h=h * .45))
        size = 78 * u * min(1, (left - w * .04) / font("sora800", 78 * u).getlength(max(line1, line2, key=len)))
        text(line1, w * .03, h * .56, left - w * .02, size)
        text(line2, w * .03, h * .56 + size * 1.15, left - w * .02, size, brand=True)
        text(url, w * .03, h * .56 + size * 2.8, left - w * .02, 46 * u)
        ls.append(dict(T, type="strip", name="Partners", x=w * .44, y=h * .08, w=w * .52, h=h * .84))
    else:
        partners = kind == "partners"
        lh = h * (.2 if partners else .4)
        y = h * (.06 if partners else .12)
        ls.append(dict(T, type="logo", name="brand logo", asset_id=logo.id, x=w * .1, y=y, w=w * .8, h=lh))
        y += lh + 26 * u
        size = 86 * u
        text(line1, 0, y, w, size)
        text(line2, 0, y + size * 1.12, w, size, brand=True)
        y += size * 2.5
        if partners:
            ls.append(dict(T, type="strip", name="Partners", x=w * .05, y=y, w=w * .9, h=h * .84 - y))
            y = h * .87
        text(url, 0, y, w, 58 * u)
    doc = {"bg": {"colors": ["#241447", "#0b0812"], "angle": 90}, "layers": ls}
    return render(s, doc, w, h, 0)
