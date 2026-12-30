import argparse
import getpass
import logging
import sys
import time
import webbrowser
from pathlib import Path

from . import config


def _lan():
    """This computer's address on the home network. Nothing is sent."""
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as k:
        try:
            k.connect(("192.0.2.1", 9))
            return k.getsockname()[0]
        except OSError:
            return socket.gethostname()


def main():
    ap = argparse.ArgumentParser(prog="python -m studio", description="UGN Marketing")
    sub = ap.add_subparsers(dest="cmd")
    run = sub.add_parser("run", help="start the studio")
    run.add_argument("--open", action="store_true", help="open it in the browser")
    sub.add_parser("worker", help="run only the background work (used by Docker)")
    sub.add_parser("backup", help="make a backup")
    rs = sub.add_parser("restore", help="put a backup back (stop the studio first)")
    rs.add_argument("file")
    pw = sub.add_parser("reset-password", help="set a new password for someone who is locked out")
    pw.add_argument("username")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)  # request addresses can hold webhook secrets
    logging.getLogger("alembic").setLevel(logging.WARNING)

    if a.cmd == "restore":
        from . import backup
        aside = backup.restore(Path(a.file))
        print("Restored." + (f" What was there before is in {aside}" if aside else ""))
        return
    if a.cmd == "backup":
        from . import backup
        print(backup.create())
        return
    if a.cmd == "reset-password":
        from sqlalchemy import delete, select

        from . import db, security
        from .models import Login, User
        new = getpass.getpass("New password (10 or more characters): ")
        if len(new) < 10:
            sys.exit("Too short.")
        with db.session() as s:
            u = s.scalar(select(User).where(User.username == a.username.lower()))
            if not u:
                sys.exit("No such user.")
            u.pw = security.hash_password(new)
            s.execute(delete(Login).where(Login.user_id == u.id))
        print("Done.")
        return
    if a.cmd == "worker":
        from . import worker
        while not config.DB_FILE.exists():
            time.sleep(1)
        time.sleep(3)  # let the web service finish its first-run set-up
        worker.start()
        while True:
            time.sleep(3600)

    import uvicorn
    url = config.PUBLIC_URL or f"http://127.0.0.1:{config.PORT}"
    print(f"\n  UGN Marketing: {url}", flush=True)
    if config.HOST == "0.0.0.0" and not config.PUBLIC_URL:
        print(f"  From a phone on the same Wi-Fi: http://{_lan()}:{config.PORT}")
    print("  Keep this window open. Press Ctrl+C to stop.\n", flush=True)
    if getattr(a, "open", False):
        import threading
        threading.Timer(3, webbrowser.open, [url]).start()
    uvicorn.run("studio.app:app", host=config.HOST, port=config.PORT, log_level="warning", proxy_headers=bool(config.PUBLIC_URL), forwarded_allow_ips="*" if config.PUBLIC_URL else None)


main()
