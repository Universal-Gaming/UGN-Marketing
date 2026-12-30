"""Settings come from environment variables (or a .env file) and all have safe defaults."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_env():
    p = ROOT / ".env"
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"'))


_load_env()

DATA = Path(os.environ.get("STUDIO_DATA", ROOT / "data")).resolve()
HOST = os.environ.get("STUDIO_HOST", "127.0.0.1")
PORT = int(os.environ.get("STUDIO_PORT", "8700"))
# Address people outside this computer use. Tracked links only work publicly once this is real.
PUBLIC_URL = os.environ.get("STUDIO_PUBLIC_URL", "").rstrip("/")
SECURE_COOKIES = PUBLIC_URL.startswith("https://")
MAX_UPLOAD = int(os.environ.get("STUDIO_MAX_UPLOAD_MB", "4096")) * 1024 * 1024
WORKER = os.environ.get("STUDIO_WORKER", "inline")  # inline | off (run `python -m studio worker` separately)
FFMPEG_THREADS = os.environ.get("STUDIO_FFMPEG_THREADS", "0")
JOB_TIMEOUT = int(os.environ.get("STUDIO_JOB_TIMEOUT_MIN", "120")) * 60
SESSION_HOURS = int(os.environ.get("STUDIO_SESSION_HOURS", "72"))

DB_FILE = DATA / "studio.db"
MEDIA = DATA / "media"
BRAND = DATA / "brand"
TMP = DATA / "tmp"
BACKUPS = DATA / "backups"


def ensure_dirs():
    for d in (DATA, MEDIA, BRAND, TMP, BACKUPS):
        d.mkdir(parents=True, exist_ok=True)
