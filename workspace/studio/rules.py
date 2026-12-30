"""Brand compliance. Every rule here is checked on the server before anything can be approved or posted."""
import re
from urllib.parse import urlsplit

from sqlalchemy import select

from . import brand, config
from .core import setting
from .models import Asset, Campaign, Media, Partner, Variant, Workspace
from .platforms import P, full_text, length

KINDS = {
    "official": "Official brand", "partner": "Individual partner", "joint": "brand with partners",
    "educational": "Educational", "recruitment": "Partner recruitment", "internal": "Internal",
}
NETWORK_KINDS = {"official", "joint", "educational", "recruitment"}
URL = re.compile(r"(?:https?://)?(?:[a-z0-9-]+\.)+(?:com|net|org|gg|us|uk|au|tv|be|io|me|link|gl|ly|co|app|dev|xyz|info|shop|club|online|site)\b(?:/[^\s<>\"')\]]*)?", re.I)
FACTS = re.compile(r"\b\d[\d,.]*\+?\s*(?:k\b|players?|members?|servers?|hubs?|partners?|communit\w+|bots?|followers?)|24/7|\b(?:every|any|all)\s+(?:device|platform|console)s?\b"
                   r"|\b(?:first|biggest|largest|best|only|fastest|#1|number one)\b|\b(?:launch\w*|opens?|live)\s+(?:on|at|this|next|tomorrow|today)\b", re.I)


def post_kind(s, post):
    c = s.get(Campaign, post.campaign_id) if post.campaign_id else None
    return c.kind if c else post.kind


def names_in(text, partners):
    """Partner ids named in some words. Short names such as UGN count too."""
    found = set()
    for p in partners:
        for n in [p.name, *(p.aliases or [])]:
            if n and re.search(rf"(?<![\w@#]){re.escape(n)}(?!\w)|[@#]{re.escape(n.replace(' ', ''))}\b", text, re.I):
                found.add(p.id)
    return found


def invite(u):
    m = re.fullmatch(r"(?:https?://)?(?:www\.)?(?:discord\.gg|discord(?:app)?\.com/invite)/([\w-]+)/?(?:\?.*)?", u.strip(), re.I)
    return m.group(1) if m else None


def approved_url(s, u):
    """None when the address is approved, otherwise the reason it isn't."""
    code = invite(u)
    ws = s.scalar(select(Workspace).where(Workspace.kind == "network"))
    partners = s.scalars(select(Partner).where(Partner.status == "active")).all()
    if code or re.match(r"(?:https?://)?(?:www\.)?(?:discord\.gg|discord(?:app)?\.com/invite)\b", u, re.I):
        ok = {invite(x or "") for x in [(ws.voice or {}).get("discord", "") if ws else "", *[p.discord for p in partners]]} - {None}
        return None if code in ok else f"{u} isn't one of the approved Discord invites."
    try:
        parts = urlsplit(u if "://" in u else "https://" + u)
        host = (parts.hostname or "").lower()
    except ValueError:
        return f"{u} isn't a valid address."
    if parts.scheme not in ("http", "https") or parts.username or not host:
        return f"{u} isn't a valid address."
    hosts = {h.lower() for h in setting(s, "approved_hosts")}
    for x in [config.PUBLIC_URL, (ws.voice or {}).get("website", "") if ws else "", *[p.website for p in partners]]:
        if x:
            hosts.add((urlsplit(x).hostname or "").lower())
    return None if host in hosts or host.removeprefix("www.") in hosts else f"{host} isn't on the approved websites list."


def check(s, post):
    out = []

    def add(id_, level, label, detail="", fix=""):
        out.append(dict(id=id_, level=level, label=label, detail=detail, fix=fix))

    ws = s.get(Workspace, post.workspace_id)
    kind = post_kind(s, post)
    voice = ws.voice or {}
    variants = s.scalars(select(Variant).where(Variant.post_id == post.id, Variant.status != "cancelled")).all()
    partners = brand.roster(s)
    everyone = {p.id for p in partners}
    pname = {p.id: p.name for p in s.scalars(select(Partner))}
    not_active = s.scalars(select(Partner).where(Partner.status != "active")).all()

    if kind not in KINDS:
        add("kind", "fail", "Say what sort of post this is", "Without this the brand rules can't be applied.", "Pick a campaign or a post type.")
        return out
    if kind == "official" and ws.kind != "network":
        add("kind", "fail", "Official brand posts belong in the main workspace", "", "Move it, or change the post type.")
    else:
        add("kind", "pass", f"Post type: {KINDS[kind]}")
    if not variants:
        add("platforms", "fail", "No platform chosen", "", "Add at least one platform.")

    # everything people will read, with approved credits taken out
    texts = {f"{P[v.platform]['label']} caption": "\n".join([v.title, full_text(v.platform, v.caption, v.hashtags, post.link)]) for v in variants}
    ids = []
    for v in variants:
        for m in (v.media if v.media is not None else post.media) or []:
            if m not in ids:
                ids.append(m)
    media = [m for m in (s.get(Media, i) for i in ids) if m]
    if len(media) != len(ids) or any(m.workspace_id != ws.id for m in media):
        add("media", "fail", "A picture or video is missing", "", "Attach it again from this workspace's library.")
    for m in media:
        if (m.shown or {}).get("text"):
            texts[f"Words on “{m.name}”"] = m.shown["text"]

    credits = setting(s, "allowed_credits")

    def strip_credits(t):
        for c in credits:
            t = re.sub(re.escape(c), " ", t, flags=re.I)
        return t

    scoped = kind in NETWORK_KINDS
    network = s.scalar(select(Workspace).where(Workspace.kind == "network"))
    network_name = ((network.voice or {}).get("full_name") or network.name) if network else ""
    says_fbnc = bool(network_name) and any(re.search(r"(?<!\w)" + re.escape(network_name) + r"(?!\w)", t, re.I) for t in texts.values())
    shows_fbnc = any((m.shown or {}).get("fbnc") for m in media)
    if kind == "partner" and (says_fbnc or shows_fbnc):
        add("scope", "fail", "This partner post uses the main brand's name or logo",
            "Then it counts as an network ad and needs the network rules and approval.", "Change the post type to “brand with partners”, or remove the main brand.")

    # --- logos, one picture or video at a time -------------------------------------------------
    for m in media:
        sh = m.shown
        if kind == "internal":
            break
        if sh is None or sh.get("unknown"):
            what = ", ".join(sh["unknown"]) if sh else m.name
            add(f"shown:{m.id}", "review", f"Which logos can be seen in “{m.name}”?",
                f"The studio can't tell reliably from a finished picture or video ({what}).", "Open it in the library and tick the logos you can see.")
            continue
        for pb in sh.get("problems", []):
            add(f"layout:{m.id}:{len(out)}", "fail", f"Layout problem in “{m.name}”", pb, "Fix the design and export it again.")
        for aid, digest in sh.get("assets", {}).items():
            a = s.get(Asset, int(aid))
            if not a or a.status != "approved" or a.sha256 != digest:
                add(f"asset:{m.id}:{aid}", "fail", f"“{m.name}” uses a logo that isn't approved any more",
                    a.name if a else "", "Export the design again with the current logo.")
            elif not brand.intact(a):
                add(f"asset:{m.id}:{aid}", "fail", f"The original file for {a.name} is missing or changed", "", "Upload the original under Brand.")
        if not scoped:
            continue
        logos = set(sh.get("logos", []))
        if logos and logos != everyone:
            miss, extra = everyone - logos, logos - everyone
            d = ("Missing: " + ", ".join(sorted(pname[i] for i in miss)) + ". ") if miss else ""
            d += ("Not a current partner: " + ", ".join(sorted(pname.get(i, "?") for i in extra)) + ".") if extra else ""
            add(f"logos:{m.id}", "fail", f"“{m.name}” shows some partner logos but not the right set", d.strip(),
                "Use the partner strip or a partner end card so every partner is shown, or show none.")
        else:
            add(f"logos:{m.id}", "pass", f"“{m.name}”: " + ("every partner logo is shown" if logos else "no partner logos"))
        if kind in ("official", "recruitment") and not sh.get("fbnc"):
            add(f"fbnc:{m.id}", "warn", f"“{m.name}” doesn't show the brand logo", "The brand guide makes it the main mark on network ads.", "Add it unless you left it out on purpose.")

    # --- names in words ------------------------------------------------------------------------
    if scoped:
        for where, t in texts.items():
            named = names_in(strip_credits(t), partners)
            if named and named != everyone:
                add(f"names:{where}", "fail", f"{where} names some partners but not all",
                    "Named: " + ", ".join(sorted(pname[i] for i in named)) + ". Missing: " + ", ".join(sorted(pname[i] for i in everyone - named)) + ".",
                    "Name only the main brand, or name every partner.")
            gone = names_in(strip_credits(t), not_active)
            if gone:
                add(f"gone:{where}", "fail", f"{where} names a community that isn't a current partner", ", ".join(pname[i] for i in gone), "Take the name out.")
        if not any(o["id"].startswith(("names:", "gone:")) for o in out):
            add("names", "pass", "Partner names: only the main brand or everyone")

    # --- addresses, banned words, tags, length --------------------------------------------------
    bad = []
    for where, t in [*texts.items(), ("Link", post.link)]:
        for u in URL.findall(t or ""):
            u = u.rstrip(".,!?:;")
            why = approved_url(s, u)
            if why and why not in bad:
                bad.append(why)
    if bad:
        add("urls", "fail", "An address isn't approved", " ".join(bad), "Fix the address, or ask an administrator to approve it under Admin.")
    else:
        add("urls", "pass", "Website and Discord addresses are approved")

    for phrase in voice.get("prohibited", []):
        rx = rf"(?<!\w){re.escape(phrase)}(?!\w)"
        hit = [w for w, t in texts.items() if re.search(rx, t, re.I)]
        if hit:
            add(f"ban:{phrase}", "fail", f"“{phrase}” isn't allowed", "Found in: " + ", ".join(hit) + ".", "Reword it.")
    for d in voice.get("disclaimers", []):
        if scoped and not all(d.lower() in t.lower() for w, t in texts.items() if w.endswith("caption")):
            add(f"disc:{d[:20]}", "fail", "A required disclaimer is missing", d, "Add it to every caption.")

    req = [t.lower() for t in voice.get("required_tags", [])]
    for v in variants:
        lab, p = P[v.platform]["label"], P[v.platform]
        t = full_text(v.platform, v.caption, v.hashtags, post.link)
        n = length(v.platform, t)
        if n > p["limit"]:
            add(f"len:{v.platform}", "fail", f"{lab} caption is too long", f"{n:,} of {p['limit']:,} characters.", "Shorten it.")
        if not v.caption.strip() and not v.title.strip():
            add(f"empty:{v.platform}", "fail", f"{lab} has no words yet", "", "Write a caption.")
        if p["title"] and not v.title.strip():
            add(f"title:{v.platform}", "fail", f"{lab} needs a title")
        if v.platform == "youtube" and len(v.title) > 100:
            add("title:len", "fail", "YouTube titles can have up to 100 characters")
        if p["media"] and not (v.media if v.media is not None else post.media):
            add(f"needmedia:{v.platform}", "fail", f"{lab} needs a picture or video")
        have = [x.lower() for x in re.findall(r"#\w+", t)]
        if p["tags"]:
            if len(have) > p["tags"]:
                add(f"tags:{v.platform}", "fail" if v.platform in ("instagram", "tiktok") else "warn", f"{lab} has {len(have)} hashtags", f"Keep it to {p['tags']}.")
            lost = [r for r in req if r not in have]
            if lost and kind != "partner":
                add(f"reqtags:{v.platform}", "fail", f"{lab} is missing " + " and ".join(lost), "", "Add the required hashtags.")

    claims = sorted({m.group(0) for t in texts.values() for m in FACTS.finditer(strip_credits(t))})
    if claims:
        if post.facts_rev == post.rev:
            add("facts", "pass", "Claims were checked by a person", ", ".join(claims[:8]))
        else:
            add("facts", "review", "Check these claims are true", ", ".join(claims[:8]), "Tick “I've checked the facts” once you're sure, or reword.")
    if any(m.kind == "image" and not m.alt.strip() for m in media):
        add("alt", "warn", "A picture has no description for people using screen readers", "", "Add one in the library.")
    return out


def blocks(checks):
    return [c for c in checks if c["level"] in ("fail", "review")]
