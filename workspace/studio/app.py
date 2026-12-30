import logging
import secrets
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.exceptions import RequestValidationError
from sqlalchemy import select

from . import __version__, booked, config, db, seed, worker
from .models import User
from .routes import auth, content, ops, studio

WEB = config.ROOT / "web/dist"


def prepare():
    config.ensure_dirs()
    db.migrate()
    with db.session() as s:
        seed.run(s)
        if not s.scalar(select(User.id).limit(1)):
            p = config.DATA / "setup-code.txt"
            if not p.exists():
                p.write_text("-".join(secrets.token_hex(2).upper() for _ in range(3)))
            print(f"\n  First time here? Your setup code is  {p.read_text()}\n", flush=True)
    booked.load_waiting()


@asynccontextmanager
async def life(app):
    prepare()
    if config.WORKER == "inline":
        worker.start()
    yield
    worker.stop.set()


app = FastAPI(title="UGN Marketing", version=__version__, lifespan=life, docs_url=None, redoc_url=None, openapi_url=None)
for m in (auth, content, studio, ops):
    app.include_router(m.r, prefix="/api")
app.include_router(ops.public)


@app.middleware("http")
async def headers(req: Request, nxt):
    res = await nxt(req)
    h = res.headers
    h.setdefault("X-Content-Type-Options", "nosniff")
    h.setdefault("X-Frame-Options", "DENY")
    h.setdefault("Referrer-Policy", "same-origin")
    h.setdefault("Content-Security-Policy", "default-src 'self'; img-src 'self' data: blob: https://images.buffer.com https://buffer-media-uploads.s3.amazonaws.com https://static.metricool.com; media-src 'self' blob:; style-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'")
    if req.url.path.startswith("/api") and "cache-control" not in h:
        h["Cache-Control"] = "no-store"
    if config.SECURE_COOKIES:
        h.setdefault("Strict-Transport-Security", "max-age=31536000")
    return res


@app.exception_handler(RequestValidationError)
async def invalid(req, e):
    x = e.errors()[0]
    where = ".".join(str(p) for p in x["loc"][1:])
    return JSONResponse({"detail": f"Check “{where}”: {x['msg']}." if where else x["msg"]}, 422)


@app.exception_handler(Exception)
async def crash(req, e):
    logging.getLogger("studio").exception("%s %s", req.method, req.url.path)
    return JSONResponse({"detail": "Something went wrong in the studio. The details are in its log."}, 500)


@app.get("/{path:path}")
def page(path: str):
    """The web app. Unknown paths open the app itself, which shows the right screen."""
    if path.startswith("api/"):
        raise HTTPException(404, "Not found")
    f = (WEB / path).resolve()
    if path and f.is_relative_to(WEB) and f.is_file():
        return FileResponse(f, headers={"Cache-Control": "public, max-age=31536000, immutable"} if path.startswith("assets/") else None)
    if not (WEB / "index.html").exists():
        raise HTTPException(503, "The screens haven't been built yet. Run: cd web && npm install && npm run build")
    return FileResponse(WEB / "index.html", headers={"Cache-Control": "no-cache"})
