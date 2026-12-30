"""Deterministic platform caption formatting; no external AI."""
import re
from .platforms import P

def adapt(platform, master, title, link, tags, voice):
    """Fit one master text to a platform by rule, without AI: whole sentences, never cut mid-word."""
    p = P[platform]
    req = voice.get("required_tags", []) if p["tags"] else []
    seen, chosen = set(), []
    for t in [*req, *re.findall(r"#\w+", tags or "")]:
        if t.lower() not in seen:
            seen.add(t.lower())
            chosen.append(t)
    hashtags = " ".join(chosen[:p["tags"]])
    room = p["limit"] - len(hashtags) - 2
    if link:
        room -= (23 if platform == "x" else len(link)) + 2
    text = re.sub(r"\s*#\w+", "", master).strip()
    if platform in ("x", "bluesky", "threads"):
        text = re.sub(r"\n{2,}", "\n", text)
    if platform == "website":
        text = master.strip()
    if len(text) > room:
        keep = ""
        for part in re.split(r"(?<=[.!?])\s+|\n+", text):
            if len(keep) + len(part) + 1 > room:
                break
            keep = f"{keep} {part}".strip()
        text = keep or text[:room].rsplit(" ", 1)[0].rstrip(",;:") + "…"
    if platform == "instagram" and link:
        text = text[:p["limit"] - 60]
    return dict(caption=text, hashtags=hashtags, title=title[:100] if p["title"] else "")
