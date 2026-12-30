"""What each platform accepts, and how the studio can post to it. Sources: docs/capability-matrix.md (checked 2026-12-30)."""

P = {
    #  label, caption limit, max hashtags (0 = not used), needs media, title, compose page
    "discord": dict(label="Discord", limit=2000, tags=0, media=False, title=False, open="https://discord.com/channels/@me", auto=["discord"]),
    "instagram": dict(label="Instagram", limit=2200, tags=5, media=True, title=False, open="https://www.instagram.com/", auto=["buffer"]),
    "facebook": dict(label="Facebook", limit=5000, tags=5, media=False, title=False, open="https://www.facebook.com/", auto=["buffer"]),
    "x": dict(label="X", limit=280, tags=3, media=False, title=False, open="https://x.com/compose/post", auto=["buffer"]),
    "youtube": dict(label="YouTube", limit=5000, tags=5, media=True, title=True, open="https://studio.youtube.com/", auto=["buffer"]),
    "tiktok": dict(label="TikTok", limit=2200, tags=5, media=True, title=True, open="https://www.tiktok.com/upload", auto=["buffer"]),
    "bluesky": dict(label="Bluesky", limit=300, tags=3, media=False, title=False, open="https://bsky.app/", auto=["buffer"]),
    "threads": dict(label="Threads", limit=500, tags=1, media=False, title=False, open="https://www.threads.net/", auto=["buffer"]),
    "reddit": dict(label="Reddit", limit=10000, tags=0, media=False, title=True, open="https://www.reddit.com/submit", auto=[]),
    "website": dict(label="Website news", limit=20000, tags=0, media=False, title=True, open="", auto=[]),
}

VIDEO_PRESETS = {
    "landscape": (16, 9), "vertical": (9, 16), "square": (1, 1), "portrait": (4, 5), "ultrawide": (21, 9),
}


def full_text(platform, caption, hashtags, link=""):
    parts = [caption.strip()]
    if link and link not in caption:
        parts.append(link)
    if hashtags.strip() and P[platform]["tags"]:
        parts.append(hashtags.strip())
    return "\n\n".join(p for p in parts if p)


def length(platform, text):
    """X counts every link as 23 characters."""
    if platform == "x":
        import re
        text = re.sub(r"https?://\S+", "x" * 23, text)
    return len(text)
