"""Background work. Posting and video run in separate threads so a long render never delays a post."""
import logging
import shutil
import threading
import time
from datetime import timedelta

from sqlalchemy import select, update

from . import booked, config, publish, video
from .core import audit, notify, people_with
from .db import now, session
from .models import Job, Login, Post, Variant

log = logging.getLogger("studio.worker")
stop = threading.Event()
alive = {}


def claim(queue):
    with session() as s:
        jid = s.scalar(select(Job.id).where(Job.queue == queue, Job.status == "queued", Job.run_at <= now()).order_by(Job.run_at, Job.id).limit(1))
        if not jid:
            return None
        # only one worker can win this
        r = s.execute(update(Job).where(Job.id == jid, Job.status == "queued").values(status="running", beat=now(), attempts=Job.attempts + 1))
        return jid if r.rowcount else None


def recover(own=("video", "publish")):
    """After a crash: renders start again, but a post that was mid-send is never sent again without asking."""
    with session() as s:
        old = now() - timedelta(minutes=3)
        for j in s.scalars(select(Job).where(Job.status.in_(("running", "sending")), Job.queue.in_(own), (Job.beat < old) | Job.beat.is_(None))):
            if j.queue == "video":
                if j.attempts >= 3:
                    j.status, j.error = "failed", "The studio stopped three times while making this."
                else:
                    j.status, j.progress = "queued", 0
            elif j.queue == "ai":  # never started again by itself, because each try costs money
                j.status, j.key, j.error = "failed", None, "The studio stopped while this was being made. Ask again if you still want it."
            elif j.status == "running":
                j.status = "queued"
            elif j.beat and j.beat > now() - timedelta(minutes=30):
                continue  # a big upload can honestly take this long
            else:
                v = s.get(Variant, j.payload["variant_id"])
                if v and v.remote_id:
                    j.status = "queued"
                    continue
                post = s.get(Post, v.post_id)
                publish._fail(s, j, v, post, "unknown", "The studio stopped while sending. It may or may not have been posted. Look at the account, then tell the studio.")


def do_video(jid):
    with session() as s:
        j = s.get(Job, jid)
        spec, ws, uid, label = dict(j.payload), j.workspace_id, j.user_id, j.label
    fn = {"export": video.export, "still": video.still, "audio": video.audio}[spec["op"]]
    status, res, err = "done", None, ""
    try:
        res = fn(jid, spec, ws, uid)
    except video.Cancelled:
        status = "cancelled"
    except Exception as e:
        log.exception("video job %s", jid)
        status, err = "failed", str(getattr(e, "detail", "") or e)[:600]
    with session() as s:
        j = s.get(Job, jid)
        if j.status == "cancelled":
            return
        j.status, j.result, j.error, j.progress = status, res, err, 1 if status == "done" else j.progress
        if status != "cancelled" and uid in people_with(s, ws, "view"):
            notify_one(s, uid, ws, status, label, err)


def notify_one(s, uid, ws, status, label, err):
    from .models import Notice
    s.add(Notice(user_id=uid, workspace_id=ws, kind="video", link="/video",
                 text=f"Finished: {label}" if status == "done" else f"Video didn't finish: {label}. {err}"))


def loop(queue):
    while not stop.is_set():
        alive[queue] = time.time()
        try:
            jid = claim(queue)
            if jid:
                {"video": do_video, "publish": publish.run}[queue](jid)
                continue
        except Exception:
            log.exception("%s worker", queue)
        stop.wait(2)


def upkeep():
    n = 0
    while not stop.is_set():
        try:
            recover()
            booked.sync_all(new=n % 30 != 0)
            if n % 60 == 0:
                with session() as s:
                    for x in s.scalars(select(Login).where(Login.expires < now())):
                        s.delete(x)
                    free = shutil.disk_usage(config.DATA).free / 1e9
                    from .models import Workspace
                    w = s.scalar(select(Workspace).where(Workspace.kind == "network"))
                    if w and free < 5:
                        notify(s, w.id, "brand", "system", f"Storage is running low: {free:.1f} GB left.", "/admin")
                        audit(s, "system.storage_low", f"{free:.1f} GB")
                for p in config.TMP.iterdir():
                    if time.time() - p.stat().st_mtime > 86400:
                        shutil.rmtree(p, ignore_errors=True) if p.is_dir() else p.unlink(missing_ok=True)
        except Exception:
            log.exception("upkeep")
        n += 1
        stop.wait(60)


def start():
    stop.clear()
    for t in (threading.Thread(target=loop, args=("publish",), daemon=True), threading.Thread(target=loop, args=("video",), daemon=True),
                            threading.Thread(target=upkeep, daemon=True)):
        t.start()
