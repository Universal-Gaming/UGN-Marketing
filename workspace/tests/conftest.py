import os
import subprocess
import tempfile

os.environ["STUDIO_DATA"] = tempfile.mkdtemp(prefix="studio-test-")
os.environ["STUDIO_WORKER"] = "off"
os.environ["STUDIO_PUBLIC_URL"] = "http://testserver"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from studio import config, publish, video, brand, render  # noqa: E402
from studio.app import app  # noqa: E402

PW = "a long password 1"


class Person:
    """A signed-in browser."""

    def __init__(self, base, username, password=PW):
        self.c = TestClient(app, raise_server_exceptions=False)
        if username:
            r = self.c.post("/api/login", json={"username": username, "password": password})
            assert r.status_code == 200, r.text
        self.fresh()

    def fresh(self):
        self.me = self.c.get("/api/me").json()
        self.c.headers["x-csrf"] = self.me.get("csrf", "")

    def ws(self, slug="community"):
        return next(w["id"] for w in self.me["workspaces"] if w["slug"] == slug)

    def ok(self, method, path, **k):
        r = self.c.request(method, "/api" + path, **k)
        assert r.status_code == 200, f"{method} {path}: {r.status_code} {r.text}"
        return r.json() if "json" in r.headers.get("content-type", "") else r

    def no(self, code, method, path, **k):
        r = self.c.request(method, "/api" + path, **k)
        assert r.status_code == code, f"{method} {path}: {r.status_code} {r.text}"
        return r.json().get("detail", "")


@pytest.fixture(scope="session")
def boss():
    with TestClient(app) as c:
        code = (config.DATA / "setup-code.txt").read_text()
        assert c.post("/api/setup", json={"username": "boss", "password": PW, "name": "Boss", "code": "nope"}).status_code == 403
        assert c.get("/api/state").json()["setup"]
        assert c.post("/api/setup", json={"username": "boss", "password": PW, "name": "Boss", "code": code, "workspace_name":"TestNetwork"}).status_code == 200
        from studio.db import session
        from studio.models import Asset, Partner, Workspace, Post, Design, Account
        from studio.core import put_setting
        from sqlalchemy import select
        from PIL import Image
        with session() as s:
            w=s.scalar(select(Workspace))
            assert w.name=="TestNetwork" and not s.scalars(select(Partner)).all()
            assert not s.scalars(select(Asset)).all() and not s.scalars(select(Post)).all() and not s.scalars(select(Account)).all()
            assert len(s.scalars(select(Design)).all())==6
            w.voice={**w.voice,"website":"https://example.com","discord":"https://discord.gg/testinvite","required_tags":["#TestNetwork","#joinnetwork"],"prohibited":["RivalBrand","opening soon"]}
            put_setting(s,"allowed_credits",["A film by North Studio"])
            originals=config.TMP/"test-originals";originals.mkdir()
            def art(name,idx,partner=None):
                p=originals/(name+".png")
                from PIL import ImageDraw
                im=Image.new("RGB",(500,500),(19,30,60))
                ImageDraw.Draw(im).rectangle((90,90,410,410),fill=(60+idx*30,120,210))
                im.save(p)
                return brand.register(s,p,partner,name,status="approved")
            logo=art("network",0)
            for idx,(slug,name,alias) in enumerate([("north","North Realm","North"),("east","East Realm","East"),("south","South Realm","SouthRealm"),("west","West Realm","WEST")],1):
                partner=Partner(slug=slug,name=name,aliases=[alias],status="active");s.add(partner);s.flush()
                art(slug,idx,partner.id)
                s.add(Workspace(slug=slug,name=name,kind="partner",partner_id=partner.id))
            doc=render.clean({"bg":{"colors":["#111928"]},"layers":[{"type":"logo","name":"Network logo","asset_id":logo.id,"x":300,"y":20,"w":480,"h":300,"locked":True},{"type":"strip","name":"Partners","x":40,"y":400,"w":1000,"h":600,"locked":True}]},1080,1080)
            s.add(Design(name="Every partner together",is_template=True,width=1080,height=1080,doc=doc))

        yield Person(None, "boss")


@pytest.fixture
def person(boss):
    n = [0]

    def make(roles, name=None):
        n[0] += 1
        u = name or f"p{os.urandom(4).hex()}"
        boss.ok("POST", "/admin/users", json={"username": u, "name": u, "password": PW, "roles": {str(boss.ws(k)): v for k, v in roles.items()}})
        return Person(None, u)
    return make


@pytest.fixture(scope="session")
def clip():
    """Two seconds of colour bars with a tone."""
    p = config.TMP / "clip.mp4"
    subprocess.run([video.ffmpeg(), "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=4", "-f", "lavfi", "-i", "sine=440:d=4", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(p)], check=True)
    return p.read_bytes()


@pytest.fixture
def net():
    """Replaces the internet with a function the test writes."""
    import httpx

    def use(fn):
        publish.transport = httpx.MockTransport(fn)
    yield use
    publish.transport = None
