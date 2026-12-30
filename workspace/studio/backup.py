"""Backups hold everything: database, media, brand originals and the key that unlocks saved credentials. Keep them private."""
import json
import shutil
import sqlite3
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

from . import __version__, config


def create() -> Path:
    config.ensure_dirs()
    out = config.BACKUPS / f"studio-{datetime.now().strftime('%Y%m%d-%H%M%S')}.zip"
    with tempfile.TemporaryDirectory(dir=config.TMP) as t:
        snap = Path(t) / "studio.db"
        src, dst = sqlite3.connect(config.DB_FILE), sqlite3.connect(snap)
        with dst:
            src.backup(dst)  # a consistent copy even while the studio is running
        src.close(), dst.close()
        part = out.with_suffix(".part")
        with zipfile.ZipFile(part, "w", zipfile.ZIP_STORED, allowZip64=True) as z:
            z.writestr("backup.json", json.dumps({"version": __version__, "made": datetime.now().astimezone().isoformat()}))
            z.write(snap, "studio.db", zipfile.ZIP_DEFLATED)
            if (config.DATA / "secret.key").exists():
                z.write(config.DATA / "secret.key", "secret.key")
            for d in (config.MEDIA, config.BRAND):
                for f in sorted(d.rglob("*")):
                    if f.is_file():
                        z.write(f, f.relative_to(config.DATA).as_posix())
        part.replace(out)
    return out


def restore(path: Path) -> Path | None:
    """Put a backup back. What was there before is moved aside, not deleted. Stop the studio first."""
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        if "backup.json" not in names or "studio.db" not in names:
            raise SystemExit("That file isn't a studio backup.")
        if bad := z.testzip():
            raise SystemExit(f"The backup is damaged ({bad}).")
        for n in names:
            p = (config.DATA / n).resolve()
            if not p.is_relative_to(config.DATA) or n.split("/")[0] not in ("backup.json", "studio.db", "secret.key", "media", "brand"):
                raise SystemExit("The backup holds an unexpected file, so it wasn't restored.")
        aside = None
        if config.DB_FILE.exists():
            aside = config.DATA / f"before-restore-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
            aside.mkdir(parents=True)
            for n in ("studio.db", "studio.db-wal", "studio.db-shm", "secret.key", "media", "brand"):
                if (config.DATA / n).exists():
                    shutil.move(config.DATA / n, aside / n)
        config.ensure_dirs()
        for n in names:
            if n != "backup.json":
                z.extract(n, config.DATA)
    db = sqlite3.connect(config.DB_FILE)
    ok = db.execute("PRAGMA integrity_check").fetchone()[0]
    db.close()
    if ok != "ok":
        raise SystemExit(f"The restored database failed its check: {ok}")
    return aside
