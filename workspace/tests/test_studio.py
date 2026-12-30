import io
import json
import zipfile
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from PIL import Image
from sqlalchemy import select

from studio import backup, brand, config, publish, render, video, worker
from studio.db import now, session
from studio.models import Account, Asset, Audit, Job, Link, Media, Partner, Post, Variant

from .conftest import PW, Person

HOOK = "https://discord.com/api/webhooks/123456789012345678/" + "a" * 68


def png(color=(20, 20, 60), size=(600, 600)):
    b = io.BytesIO()
    Image.new("RGB", size, color).save(b, "PNG")
    return b.getvalue()


def soon(minutes=5):
    return (datetime.now(timezone.utc) + timedelta(minutes=minutes)).isoformat()


def post(who, ws, caption="Join the community at example.com #TestNetwork #joinnetwork", platforms=("discord",), **k):
    acc = k.pop("account_id", None)
    d = dict(title="Test post", kind="official", body=caption, variants=[dict(platform=p, caption=caption, account_id=acc) for p in platforms]) | k
    return who.ok("POST", f"/ws/{ws}/posts", json=d)


def levels(p, start):
    return [c["level"] for c in p["checks"] if c["id"].startswith(start)]


def approve(who, p, facts=False):
    who.ok("POST", f"/posts/{p['id']}/act", json={"action": "submit"})
    return who.ok("POST", f"/posts/{p['id']}/act", json={"action": "approve", "facts": facts})


def schedule(who, p, when=None):
    return who.ok("POST", f"/posts/{p['id']}/act", json={"action": "schedule", "scheduled_at": when or soon()})


def due(pid):
    """Pretend the planned time has come."""
    with session() as s:
        for v in s.scalars(select(Variant).where(Variant.post_id == pid)):
            for j in s.scalars(select(Job).where(Job.key == f"variant:{v.id}")):
                j.run_at = now() - timedelta(seconds=5)


def drain(queue="publish"):
    n = 0
    while jid := worker.claim(queue):
        (worker.do_video if queue == "video" else publish.run)(jid)
        n += 1
    return n


# --- signing in -------------------------------------------------------------------------------
def test_setup_only_once(boss):
    assert boss.c.post("/api/setup", json={"username": "evil", "password": PW, "name": "E", "code": "x"}).status_code == 409


def test_sign_in_needed_and_csrf(boss):
    a = Person(None, None)
    assert a.c.get("/api/ws/1/posts").status_code == 401
    b = Person(None, "boss")
    b.c.headers["x-csrf"] = "wrong"
    b.no(403, "POST", "/ws/1/tags", json={"name": "x", "tags": "#a"})


def test_login_lockout(boss, person):
    person({}, "lockme")
    a = Person(None, None)
    for _ in range(8):
        assert a.c.post("/api/login", json={"username": "lockme", "password": "bad"}).status_code == 401
    assert a.c.post("/api/login", json={"username": "lockme", "password": PW}).status_code == 429


def test_login_from_other_site_refused(boss):
    a = Person(None, None)
    assert a.c.post("/api/login", json={"username": "boss", "password": PW}, headers={"origin": "https://evil.example"}).status_code == 403


def test_turning_someone_off_signs_them_out(boss, person):
    p = person({"community": "viewer"})
    p.ok("GET", f"/ws/{p.ws()}/posts")
    boss.ok("PUT", f"/admin/users/{p.me['id']}", json={"name": "x", "active": False})
    p.no(401, "GET", f"/ws/{boss.ws()}/posts")


# --- roles and separation ------------------------------------------------------------------------
def test_workspaces_are_separate(boss, person):
    mine, theirs = boss.ws("east"), boss.ws("west")
    p = person({"east": "partner_admin"})
    assert [w["slug"] for w in p.me["workspaces"]] == ["east"]
    x = post(boss, theirs, "Hello", kind="partner")
    m = boss.ok("POST", f"/ws/{theirs}/media?name=a.png", content=png())
    for path in (f"/ws/{theirs}/posts", f"/posts/{x['id']}", f"/media/{m['id']}", f"/media/{m['id']}/file", f"/ws/{theirs}/accounts", f"/ws/{theirs}/dashboard", f"/ws/{theirs}/analytics", f"/ws/{theirs}/report.csv"):
        p.no(404, "GET", path)
    p.no(404, "PUT", f"/posts/{x['id']}", json={"title": "mine now"})
    p.no(400, "POST", f"/ws/{mine}/posts", json={"title": "t", "media": [m["id"]]})
    p.no(403, "GET", "/admin")
    p.no(403, "POST", "/partners", json={"name": "Fake"})


def test_roles_are_enforced_by_the_server(boss, person):
    ws = boss.ws()
    x = post(boss, ws)
    v, cr, pub = person({"community": "viewer"}), person({"community": "creator"}), person({"community": "publisher"})
    v.no(403, "POST", f"/ws/{ws}/posts", json={"title": "no"})
    cr.no(403, "POST", f"/ws/{ws}/campaigns", json={"name": "c", "kind": "official"})
    cr.ok("POST", f"/posts/{x['id']}/act", json={"action": "submit"})
    cr.no(403, "POST", f"/posts/{x['id']}/act", json={"action": "approve"})
    pub.no(403, "POST", f"/posts/{x['id']}/act", json={"action": "approve"})
    pub.no(409, "POST", f"/posts/{x['id']}/act", json={"action": "schedule", "scheduled_at": soon()})
    rev = person({"community": "reviewer"})
    rev.no(403, "POST", f"/posts/{x['id']}/act", json={"action": "approve"})  # official posts need an TestNetwork administrator
    person({"community": "network_admin"}).ok("POST", f"/posts/{x['id']}/act", json={"action": "approve"})


def test_partner_contact_is_private(boss, person):
    pid = boss.ok("GET", "/partners")[0]
    boss.ok("PUT", f"/partners/{pid['id']}", json={k: pid[k] for k in ("name", "aliases", "description", "website", "discord", "location", "approvers", "status", "joined")} | {"contact": "secret@example.com"})
    p = person({"east": "partner_admin"})
    assert "secret@example.com" not in json.dumps(p.ok("GET", "/partners"))


def test_self_approval_can_be_turned_off(boss):
    ws = boss.ws()
    boss.ok("PUT", "/admin/settings", json={"allow_self_approval": False})
    x = post(boss, ws)
    boss.ok("POST", f"/posts/{x['id']}/act", json={"action": "submit"})
    boss.no(403, "POST", f"/posts/{x['id']}/act", json={"action": "approve"})
    boss.ok("PUT", "/admin/settings", json={"allow_self_approval": True})


# --- brand rules -------------------------------------------------------------------------------------
def test_originals_are_untouched(boss):
    src = config.TMP / "test-originals"
    with session() as s:
        for a in s.scalars(select(Asset)):
            assert brand.intact(a) and (config.BRAND / a.path).read_bytes() == (src / a.source_filename).read_bytes()


@pytest.mark.parametrize("w,h", [(1080, 300), (300, 1200), (900, 900), (1600, 200), (500, 420)])
def test_partner_strip_is_fair(boss, w, h):
    with session() as s:
        logos, missing = brand.strip_logos(s)
        t = brand.strip_layout(w, h, logos)
        assert not missing and [x["partner_id"] for x in t] == [p.id for p in brand.roster(s)]
        for x, a in zip(t, logos):
            tx, ty, tw, th = x["tile"]
            lx, ly, lw, lh = x["logo"]
            assert abs(lw / lh - a.width / a.height) < 1e-6                       # never stretched
            assert lx >= tx and ly >= ty and lx + lw <= tx + tw + 1e-6 and ly + lh <= ty + th + 1e-6  # never cropped
            assert -1e-6 <= tx and tx + tw <= w + 1e-6 and ty + th <= h + 1e-6
        area = [x["visible"][0] * x["visible"][1] for x in t]
        assert max(area) / min(area) < 1.65


def design(who, ws, layers, w=1080, h=1080):
    d = who.ok("POST", f"/ws/{ws}/designs", json={"name": "D", "width": w, "height": h, "doc": {"bg": {"colors": ["#130f1d"]}, "layers": layers}})
    return d, who.ok("POST", f"/designs/{d['id']}/export", json={"alt": "A picture"})


def logo_id(slug=None):
    with session() as s:
        p = s.scalar(select(Partner).where(Partner.slug == slug)) if slug else None
        return brand.current_logo(s, p.id if p else None).id


def test_one_partner_logo_blocks_every_partner_logo_passes(boss):
    ws = boss.ws()
    F = dict(id="f", type="logo", asset_id=logo_id(), x=300, y=20, w=480, h=300)
    one = dict(id="g", type="logo", asset_id=logo_id("east"), x=300, y=500, w=400, h=400)
    strip = dict(id="s", type="strip", x=40, y=400, w=1000, h=600)
    _, m1 = design(boss, ws, [F, one])
    x = post(boss, ws, media=[m1["id"]])
    assert "fail" in levels(x, "logos:")
    assert "South Realm" in next(c for c in x["checks"] if c["id"].startswith("logos:"))["detail"]
    boss.no(409, "POST", f"/posts/{x['id']}/act", json={"action": "submit"})
    _, m4 = design(boss, ws, [F, strip])
    assert levels(post(boss, ws, media=[m4["id"]]), "logos:") == ["pass"]
    _, m0 = design(boss, ws, [F])
    assert levels(post(boss, ws, media=[m0["id"]]), "logos:") == ["pass"]


def test_logo_layout_problems_are_found(boss):
    ws = boss.ws()
    F = dict(id="f", type="logo", name="TestNetwork", asset_id=logo_id(), x=300, y=300, w=480, h=480)
    cases = {"on top of": [F, dict(id="r", type="rect", x=300, y=300, w=480, h=480)], "too small": [F | {"w": 60, "h": 60}], "runs off": [F | {"x": 900}], "see-through": [F | {"opacity": .4}]}
    for words, layers in cases.items():
        assert any(words in p for p in design(boss, ws, layers)[1]["shown"]["problems"]), words


def test_finished_pictures_need_a_person_to_say_what_they_show(boss):
    ws = boss.ws()
    m = boss.ok("POST", f"/ws/{ws}/media?name=ad.png", content=png((9, 9, 9)))
    x = post(boss, ws, media=[m["id"]])
    assert levels(x, "shown:") == ["review"]
    boss.ok("POST", f"/posts/{x['id']}/act", json={"action": "submit"})
    boss.no(409, "POST", f"/posts/{x['id']}/act", json={"action": "approve"})
    ids = [p["id"] for p in boss.ok("GET", "/brand")["roster"]]
    boss.ok("PATCH", f"/media/{m['id']}", json={"logos": ids[:1], "fbnc": True})
    assert "fail" in levels(boss.ok("GET", f"/posts/{x['id']}"), "logos:")
    boss.ok("PATCH", f"/media/{m['id']}", json={"logos": ids, "fbnc": True})
    boss.ok("POST", f"/posts/{x['id']}/act", json={"action": "approve"})


@pytest.mark.parametrize("text,level", [
    ("Play with WEST tonight", "fail"), ("Meet North Realm, East Realm, South Realm and West Realm", "pass"),
    ("A film by North Studio", "pass"), ("Come and play", "pass"), ("Thanks #SouthRealm", "fail")])
def test_names_all_or_none(boss, text, level):
    x = post(boss, boss.ws(), text + " example.com #TestNetwork #joinnetwork")
    assert levels(x, "names") == [level]


@pytest.mark.parametrize("text,id_", [
    ("Go to evil-site.com now", "urls"), ("Join discord.gg/notours", "urls"), ("Better than RivalBrand", "ban:"), ("Hubs opening soon", "ban:"), ("x" * 2001, "len:")])
def test_other_blocks(boss, text, id_):
    assert "fail" in levels(post(boss, boss.ws(), text), id_)


def test_fbnc_itself_is_not_mistaken_for_a_banned_word(boss):
    x = post(boss, boss.ws(), "TestNetwork is here: https://discord.gg/testinvite and https://example.com/status.")
    assert levels(x, "ban:") == [] and levels(x, "urls") == ["pass"]


def test_claims_need_checking(boss):
    x = post(boss, boss.ws(), "Over 500 players on every device")
    assert levels(x, "facts") == ["review"]
    boss.ok("POST", f"/posts/{x['id']}/act", json={"action": "submit"})
    boss.no(409, "POST", f"/posts/{x['id']}/act", json={"action": "approve"})
    assert boss.ok("POST", f"/posts/{x['id']}/act", json={"action": "approve", "facts": True})["status"] == "approved"


def test_partner_post_that_uses_fbnc_is_reclassified(boss):
    ws = boss.ws("east")
    assert levels(post(boss, ws, "New season on our SMP", kind="partner"), "scope") == []
    assert levels(post(boss, ws, "New season, part of TestNetwork", kind="partner"), "scope") == ["fail"]
    assert levels(post(boss, ws, "Hi", kind="official"), "kind") == ["fail"]


def test_new_partner_makes_old_artwork_fail(boss):
    ws = boss.ws()
    _, m = design(boss, ws, [dict(id="f", type="logo", asset_id=logo_id(), x=300, y=20, w=480, h=300), dict(id="s", type="strip", x=40, y=400, w=1000, h=600)])
    x = approve(boss, post(boss, ws, media=[m["id"]]))
    schedule(boss, x, soon(600))
    p = boss.ok("POST", "/partners", json={"name": "Fifth Realm", "status": "active"})
    boss.no(409, "PUT", f"/partners/{p['id']}", json={"name": "Fifth Realm", "status": "active"})  # no logo yet
    a = boss.ok("POST", f"/brand?name=Fifth&filename=five.png&partner_id={p['id']}", content=png((200, 30, 30)))
    boss.ok("PATCH", f"/brand/{a['id']}", json={"status": "approved"})
    boss.ok("PUT", f"/partners/{p['id']}", json={"name": "Fifth Realm", "status": "active"})
    assert "fail" in levels(boss.ok("GET", f"/posts/{x['id']}"), "logos:")
    assert any("Fifth Realm joined" in n["text"] for n in boss.ok("GET", "/notices"))
    due(x["id"])
    drain()
    got = boss.ok("GET", f"/posts/{x['id']}")
    assert got["status"] == "failed" and "brand check" in got["variants"][0]["error"]
    boss.ok("PUT", f"/partners/{p['id']}", json={"name": "Fifth Realm", "status": "left"})


def test_locked_template_parts(boss, person):
    ws = boss.ws()
    cr = person({"community": "creator"})
    t = next(t for t in cr.ok("GET", f"/ws/{ws}/designs")["templates"] if t["name"] == "Every partner together")
    d = cr.ok("POST", f"/ws/{ws}/designs/copy", json={"template_id": t["id"], "name": "Mine"})
    body = {k: d[k] for k in ("name", "width", "height", "doc")}
    cut = body | {"doc": d["doc"] | {"layers": [l for l in d["doc"]["layers"] if l["type"] != "strip"]}}
    cr.no(403, "PUT", f"/designs/{d['id']}", json=cut)
    for l in d["doc"]["layers"]:
        if l["type"] == "text" and not l["locked"]:
            l["text"] = "HELLO"
    cr.ok("PUT", f"/designs/{d['id']}", json=body)
    boss.ok("PUT", f"/designs/{d['id']}", json=cut)


@pytest.mark.parametrize("w,h", [(1080, 1920), (1920, 1080), (1080, 1350), (2560, 1080)])
def test_templates_resize_without_breaking_logos(boss, w, h):
    ws = boss.ws()
    for t in boss.ok("GET", f"/ws/{ws}/designs")["templates"]:
        d = boss.ok("POST", f"/ws/{ws}/designs/copy", json={"template_id": t["id"], "name": "R", "width": w, "height": h})
        with session() as s:
            shown = render.render(s, d["doc"], w, h, ws)[1]
        assert not shown["problems"], (t["name"], shown["problems"])


# --- approval and editing -------------------------------------------------------------------------------
def test_editing_after_approval_needs_approval_again(boss):
    ws = boss.ws()
    x = schedule(boss, approve(boss, post(boss, ws)))
    assert x["status"] == "scheduled"
    body = {k: x[k] for k in ("title", "kind", "body", "link", "media", "scheduled_at", "notes")} | {"variants": [{"platform": "discord", "caption": "Changed words"}]}
    same = boss.ok("PUT", f"/posts/{x['id']}", json=body | {"notes": "just a note", "variants": [{"platform": "discord", "caption": x["variants"][0]["caption"]}]})
    assert same["status"] == "scheduled"
    y = boss.ok("PUT", f"/posts/{x['id']}", json=body)
    assert y["status"] == "draft" and y["approved_rev"] is None
    due(x["id"])
    assert drain() == 0


def test_two_editors_dont_overwrite(boss):
    x = post(boss, boss.ws())
    body = {"title": "A", "kind": "official", "variants": [], "rev": x["rev"]}
    boss.ok("PUT", f"/posts/{x['id']}", json=body)
    boss.no(409, "PUT", f"/posts/{x['id']}", json=body | {"title": "B"})


def test_times_keep_daylight_saving(boss):
    ws = boss.ws()
    for iso, utc in (("2027-04-03T12:00:00+11:00", "2027-04-03T01:00:00+00:00"), ("2027-04-05T12:00:00+10:00", "2027-04-05T02:00:00+00:00")):
        assert post(boss, ws, scheduled_at=iso)["scheduled_at"] == utc
    boss.no(400, "POST", f"/ws/{ws}/posts", json={"title": "t", "scheduled_at": "2027-04-05T12:00:00"})
    r = boss.ok("POST", f"/ws/{ws}/plan", json={"start": "2027-04-01", "days": 7, "per_week": 7, "hour": 12, "themes": ["education"]})["items"]
    assert {i["when"][11:] for i in r} == {"12:00:00+11:00", "12:00:00+10:00"}  # noon stays noon across the change


# --- posting -----------------------------------------------------------------------------------------------
@pytest.fixture
def hook(boss, net):
    net(lambda q: httpx.Response(200, json={"name": "News", "guild_id": "9", "channel_id": "8"}))
    ws = boss.ws()
    a = boss.ok("POST", f"/ws/{ws}/accounts", json={"platform": "discord", "provider": "discord", "name": "News", "secret": HOOK})
    assert "secret" not in a and "a" * 30 not in json.dumps(boss.ok("GET", f"/ws/{ws}/accounts"))
    with session() as s:
        assert HOOK not in s.get(Account, a["id"]).secret
    return a


def test_only_real_webhooks(boss, net):
    net(lambda q: (_ for _ in ()).throw(AssertionError("must not be called")))
    for u in ("http://169.254.169.254/latest", "https://discord.com.evil.io/api/webhooks/123456789012345678/" + "a" * 68, "https://discord.com/api/users/@me", "file:///etc/passwd"):
        boss.no(400, "POST", f"/ws/{boss.ws()}/accounts", json={"platform": "discord", "provider": "discord", "name": "x", "secret": u})


def test_discord_post_goes_out_once(boss, net, hook):
    sent = []

    def fake(q):
        sent.append(q)
        return httpx.Response(200, json={"id": "777", "channel_id": "8"})
    net(fake)
    x = schedule(boss, approve(boss, post(boss, boss.ws(), account_id=hook["id"])))
    assert drain() == 0  # not due yet
    due(x["id"])
    drain(), drain()
    assert len(sent) == 1 and json.loads(sent[0].content)["allowed_mentions"] == {"parse": []}
    got = boss.ok("GET", f"/posts/{x['id']}")
    v = got["variants"][0]
    assert got["status"] == "published" and v["how"] == "auto" and v["url"] == "https://discord.com/channels/9/8/777"
    boss.no(409, "POST", f"/posts/{x['id']}/act", json={"action": "schedule", "scheduled_at": soon()})


@pytest.mark.parametrize("fail", ["timeout", "500"])
def test_lost_answers_are_never_sent_again(boss, net, hook, fail):
    n = []

    def fake(q):
        n.append(1)
        if fail == "timeout":
            raise httpx.ReadTimeout("slow", request=q)
        return httpx.Response(502)
    net(fake)
    x = schedule(boss, approve(boss, post(boss, boss.ws(), account_id=hook["id"])))
    due(x["id"])
    drain(), due(x["id"]), drain()
    got = boss.ok("GET", f"/posts/{x['id']}")
    assert len(n) == 1 and got["variants"][0]["status"] == "unknown"
    v = got["variants"][0]["id"]
    assert boss.ok("POST", f"/variants/{v}/record", json={"result": "published", "url": "https://discord.com/x"})["status"] == "published"


def test_crash_while_sending_is_not_repeated(boss, hook):
    x = schedule(boss, approve(boss, post(boss, boss.ws(), account_id=hook["id"])))
    due(x["id"])
    jid = worker.claim("publish")
    with session() as s:
        j = s.get(Job, jid)
        j.status, j.beat = "sending", now() - timedelta(hours=1)
        s.get(Variant, j.payload["variant_id"]).status = "publishing"
    worker.recover()
    assert boss.ok("GET", f"/posts/{x['id']}")["variants"][0]["status"] == "unknown"
    assert drain() == 0


def test_connection_refused_and_rate_limits_try_again(boss, net, hook):
    n = []

    def fake(q):
        n.append(1)
        if len(n) == 1:
            raise httpx.ConnectError("down", request=q)
        if len(n) == 2:
            return httpx.Response(429, headers={"retry-after": "3"}, json={})
        return httpx.Response(200, json={"id": "1", "channel_id": "8"})
    net(fake)
    x = schedule(boss, approve(boss, post(boss, boss.ws(), account_id=hook["id"])))
    for _ in range(3):
        due(x["id"])
        drain()
    assert len(n) == 3 and boss.ok("GET", f"/posts/{x['id']}")["status"] == "published"


def test_late_posts_wait_for_a_person(boss, net, hook):
    net(lambda q: (_ for _ in ()).throw(AssertionError("must not post late")))
    x = schedule(boss, approve(boss, post(boss, boss.ws(), account_id=hook["id"])))
    with session() as s:
        for j in s.scalars(select(Job).where(Job.status == "queued", Job.queue == "publish")):
            j.run_at = now() - timedelta(hours=3)
    drain()
    assert boss.ok("GET", f"/posts/{x['id']}")["variants"][0]["status"] == "missed"


def test_unschedule_stops_it(boss, net, hook):
    net(lambda q: (_ for _ in ()).throw(AssertionError("must not post")))
    x = schedule(boss, approve(boss, post(boss, boss.ws(), account_id=hook["id"])))
    due(x["id"])
    assert boss.ok("POST", f"/posts/{x['id']}/act", json={"action": "unschedule"})["status"] == "approved"
    assert drain() == 0
    schedule(boss, x)  # and it can be scheduled again


def test_wrong_brand_account_refused(boss, hook):
    ws = boss.ws("west")
    boss.no(400, "POST", f"/ws/{ws}/posts", json={"title": "t", "kind": "partner", "variants": [{"platform": "discord", "caption": "x", "account_id": hook["id"]}]})


def test_by_hand_posts_are_never_marked_published_by_themselves(boss):
    ws = boss.ws()
    x = schedule(boss, approve(boss, post(boss, ws, platforms=("x", "facebook"))))
    due(x["id"])
    drain()
    got = boss.ok("GET", f"/posts/{x['id']}")
    assert {v["status"] for v in got["variants"]} == {"ready"} and got["status"] == "publishing"
    a, b = [v["id"] for v in got["variants"]]
    assert boss.ok("POST", f"/variants/{a}/record", json={"result": "published", "url": "https://x.com/joinnetwork/status/1"})["status"] == "publishing"
    done = boss.ok("POST", f"/variants/{b}/record", json={"result": "published"})
    assert done["status"] == "published" and {v["how"] for v in done["variants"]} == {"manual"}


def test_buffer_flow(boss, net):
    log = []

    def fake(q):
        if q.url.host == "uploads.buffer.com":
            log.append("upload")
            return httpx.Response(201, json={"id": "asset1", "status": "processing"})
        d = json.loads(q.content)
        t = d["query"]
        if "organizations" in t:
            return httpx.Response(200, json={"data": {"account": {"organizations": [{"id": "o1", "name": "TestNetwork"}]}}})
        if "channels(" in t:
            return httpx.Response(200, json={"data": {"channels": [{"id": "c1", "name": "joinnetwork", "displayName": "TestNetwork", "service": "instagram"}, {"id": "c2", "name": "joinnetwork", "displayName": None, "service": "twitter"}]}})
        if "assets(" in t:
            return httpx.Response(200, json={"data": {"assets": {"edges": [{"node": {"id": "asset1", "status": "ready"}}]}}})
        if "createPost" in t:
            log.append(d["variables"]["i"])
            return httpx.Response(200, json={"data": {"createPost": {"__typename": "PostActionSuccess", "post": {"id": "bp1"}}}})
        if "metrics" in t:
            return httpx.Response(200, json={"data": {"post": {"metrics": [{"type": "likes", "value": 12}], "metricsUpdatedAt": None}}})
        n = sum(1 for x in log if x == "status")
        log.append("status")
        return httpx.Response(200, json={"data": {"post": {"id": "bp1", "status": "sent" if n else "sending", "externalLink": "https://www.instagram.com/p/abc" if n else None, "error": None}}})
    net(fake)
    ws = boss.ws()
    assert [c["platform"] for c in boss.ok("POST", f"/ws/{ws}/accounts/buffer-channels", json={"secret": "k"})] == ["instagram", "x"]
    a = boss.ok("POST", f"/ws/{ws}/accounts", json={"platform": "instagram", "provider": "buffer", "name": "TestNetwork", "secret": "k", "meta": {"channel_id": "c1"}})
    _, m = design(boss, ws, [dict(id="f", type="logo", asset_id=logo_id(), x=200, y=200, w=680, h=680)])
    x = schedule(boss, approve(boss, post(boss, ws, platforms=("instagram",), media=[m["id"]], account_id=a["id"])))
    due(x["id"]), drain()
    assert boss.ok("GET", f"/posts/{x['id']}")["variants"][0]["status"] == "publishing"  # accepted isn't published
    due(x["id"]), drain(), due(x["id"]), drain()
    v = boss.ok("GET", f"/posts/{x['id']}")["variants"][0]
    assert v["status"] == "published" and v["url"].endswith("/abc")
    made = [x for x in log if isinstance(x, dict)]
    assert len(made) == 1 and made[0]["mode"] == "shareNow" and made[0]["metadata"]["instagram"]["type"] == "post" and log.count("upload") == 1
    assert boss.ok("POST", f"/ws/{ws}/metrics/refresh")["updated"] == 1


# --- library and video ------------------------------------------------------------------------------------------
def test_uploads_are_checked_by_content(boss):
    ws = boss.ws()
    for name, data in (("a.png", b"<html><script>alert(1)</script>"), ("a.svg", b"<svg onload=alert(1)>"), ("a.mp4", b"#EXTM3U\n#EXTINF:1,\nfile:///etc/passwd\n"), ("a.exe", b"MZ" * 50), ("e.png", b"")):
        boss.no(400, "POST", f"/ws/{ws}/media?name={name}", content=data)
    m = boss.ok("POST", f"/ws/{ws}/media", params={"name": "../../../../etc/x.png"}, content=png((1, 2, 3)))
    assert "/" not in m["name"] and not (config.DATA.parent / "etc").exists()
    assert boss.ok("POST", f"/ws/{ws}/media?name=again.png", content=png((1, 2, 3)))["duplicate"]
    r = boss.c.get(f"/api/media/{m['id']}/file")
    assert r.headers["x-content-type-options"] == "nosniff" and "sandbox" in r.headers["content-security-policy"]


@pytest.fixture(scope="module")
def film(boss, clip):
    return boss.ok("POST", f"/ws/{boss.ws()}/media?name=film.mp4", content=clip)


def test_video_versions(boss, film):
    ws = boss.ws()
    assert (film["width"], film["height"]) == (640, 360) and abs(film["duration"] - 4) < .15 and film["has_preview"]
    before = brand.sha(config.MEDIA / _path(film["id"]))
    sub = boss.ok("POST", f"/ws/{ws}/subtitles", json={"name": "words", "text": "1\n00:00:00,500 --> 00:00:01,500\nHello {there}\n\n2\n00:00:02,000 --> 00:00:03,500\nIt's: 100% real, isn't it?"})
    base = dict(name="Cut", segments=[{"media_id": film["id"], "start": 0, "end": 1.5}, {"media_id": film["id"], "start": 2, "end": 3.5}], subs_id=sub["id"], fade_in=.2, fade_out=.3, loudness=True,
                watermark={"asset_id": logo_id(), "pos": "tr", "size": .2}, end_card="partners", end_seconds=2)
    sizes = [dict(label="vertical", w=270, h=480, mode="blur"), dict(label="square", w=360, h=360, mode="crop"), dict(label="wide", w=640, h=360, mode="fit"), dict(label="brand", w=288, h=360, mode="brand")]
    r = boss.ok("POST", f"/ws/{ws}/video/export", json=base | {"sizes": sizes})
    drain("video")
    jobs = {j["id"]: j for j in boss.ok("GET", f"/ws/{ws}/jobs")}
    for jid, z in zip(r["jobs"], sizes):
        j = jobs[jid]
        assert j["status"] == "done", j["error"]
        m = boss.ok("GET", f"/media/{j['result']['media_id']}")
        assert (m["width"], m["height"]) == (z["w"], z["h"]) and abs(m["duration"] - 5) < .2
        assert m["shown"]["unknown"] == ["film.mp4"] and len(m["shown"]["logos"]) == 4  # the clip itself still needs a person to look
    assert brand.sha(config.MEDIA / _path(film["id"])) == before  # the original is untouched
    # ticking "nothing" can't hide the logos the studio put there itself
    m = boss.ok("PATCH", f"/media/{jobs[r['jobs'][0]]['result']['media_id']}", json={"logos": [], "fbnc": True})
    assert len(m["shown"]["logos"]) == 4


def _path(i):
    with session() as s:
        return s.get(Media, i).path


def test_video_tools_and_cancel(boss, film):
    ws = boss.ws()
    ids = [boss.ok("POST", f"/ws/{ws}/video/tool", json={"op": op, "media_id": film["id"], "at": 1})["jobs"][0] for op in ("still", "audio")]
    ids.append(boss.ok("POST", f"/ws/{ws}/video/export", json=dict(name="No", segments=[{"media_id": film["id"]}], sizes=[dict(w=360, h=360)]))["jobs"][0])
    boss.ok("POST", f"/jobs/{ids[2]}/cancel")
    drain("video")
    j = {x["id"]: x for x in boss.ok("GET", f"/ws/{ws}/jobs")}
    assert [j[i]["status"] for i in ids] == ["done", "done", "cancelled"], [j[i]["error"] for i in ids]
    snd = boss.ok("GET", f"/media/{j[ids[1]]['result']['media_id']}")
    assert snd["kind"] == "audio"
    r = boss.ok("POST", f"/ws/{ws}/video/export", json=dict(name="Song", segments=[{"media_id": film["id"], "end": 2}], sizes=[dict(w=360, h=360)], music_id=snd["id"], music_mode="mix", music_volume=.4, max_mb=2))
    drain("video")
    x = next(q for q in boss.ok("GET", f"/ws/{ws}/jobs") if q["id"] == r["jobs"][0])
    assert x["status"] == "done", x["error"]


def test_subtitle_formats():
    c = video.parse_subs("WEBVTT\n\n00:01.000 --> 00:02.500 align:start\nHi\n\nbad\n\n00:00:03.000 --> 00:00:04.000\nTwo\nlines")
    assert c == [(1, 2.5, "Hi"), (3, 4, "Two\nlines")] and video.parse_subs(video.to_srt(c)) == c


# --- links, reports, backup ------------------------------------------------------------------------------------------
def test_links(boss):
    ws = boss.ws()
    camp = boss.ok("POST", f"/ws/{ws}/campaigns", json={"name": "Partner drive", "kind": "recruitment"})
    k = boss.ok("POST", f"/ws/{ws}/links", json={"dest": "https://example.com/#owners", "campaign_id": camp["id"], "platform": "instagram"})
    assert "utm_source=instagram" in k["dest"] and "utm_campaign=partner-drive" in k["dest"] and k["dest"].endswith("#owners")
    d = boss.ok("POST", f"/ws/{ws}/links", json={"dest": "https://discord.gg/testinvite"})
    assert d["kind"] == "discord" and "utm" not in d["dest"]
    for bad in ("https://evil.example.com", "javascript:alert(1)", "https://example.com@evil.com/", "https://discord.gg/nope", "//evil.com"):
        boss.no(400, "POST", f"/ws/{ws}/links", json={"dest": bad})
    c = Person(None, None).c
    ua = {"user-agent": "Mozilla/5.0 Chrome"}
    r = c.get(f"/r/{k['slug']}", follow_redirects=False, headers=ua)
    assert r.status_code == 302 and r.headers["location"] == k["dest"]
    c.get(f"/r/{k['slug']}", follow_redirects=False, headers={"user-agent": "Discordbot/2.0"})
    got = next(x for x in boss.ok("GET", f"/ws/{ws}/links") if x["id"] == k["id"])
    assert (got["clicks"], got["bots"]) == (1, 1)
    assert c.get("/r/none", follow_redirects=False).status_code == 404
    with session() as s:  # even if a row were tampered with, the redirect checks again
        s.get(Link, k["id"]).dest = "https://evil.example.com"
    assert c.get(f"/r/{k['slug']}", follow_redirects=False).status_code == 404


def test_qr_codes_scan(boss):
    import io

    import zxingcpp  # the family of reader phones use; OpenCV's own misses about 1 good code in 100
    from PIL import Image
    k = boss.ok("POST", f"/ws/{boss.ws()}/links", json={"dest": "https://example.com"})
    for q in ("", "?logo=true&fg=%232a1659", "?size=300"):
        r = boss.ok("GET", f"/links/{k['id']}/qr.png{q}")
        assert [x.text for x in zxingcpp.read_barcodes(Image.open(io.BytesIO(r.content)))] == [k["url"]], q
    boss.no(400, "GET", f"/links/{k['id']}/qr.png?fg=%23888888&bg=%23999999")


def test_report_only_uses_real_numbers(boss):
    ws = boss.ws("south")
    r = boss.ok("GET", f"/ws/{ws}/analytics")
    assert r["posts"] == [] and r["website_clicks"] == 0 and r["followers"] == []
    x = schedule(boss, approve(boss, post(boss, ws, "Hello", kind="partner", title="=1+1 <b>x</b>")))
    due(x["id"]), drain()
    v = x["variants"][0]["id"]
    boss.no(409, "POST", f"/ws/{ws}/metrics", json={"variant_id": v, "values": {"views": 5}})
    boss.ok("POST", f"/variants/{v}/record", json={"result": "published"})
    boss.ok("POST", f"/ws/{ws}/metrics", json={"variant_id": v, "values": {"views": 50}})
    html = boss.ok("GET", f"/ws/{ws}/report.html").text
    assert "&lt;b&gt;x" in html and "<b>x</b>" not in html and ">50<" in html and "–" in html
    assert "'=1+1" in boss.ok("GET", f"/ws/{ws}/report.csv").text


def test_adapt_fits_every_platform(boss):
    text = "First sentence about the network. " * 20 + "#extra"
    r = boss.ok("POST", f"/ws/{boss.ws()}/adapt", json={"platforms": list("x"), "body": text, "link": "https://example.com"})
    from studio.platforms import P, full_text, length
    r = boss.ok("POST", f"/ws/{boss.ws()}/adapt", json={"platforms": list(P), "body": text, "title": "T", "link": "https://example.com", "tags": "#a #b #c #d #e #f"})
    for p, v in r.items():
        assert length(p, full_text(p, v["caption"], v["hashtags"], "https://example.com")) <= P[p]["limit"], p
        assert v["hashtags"].count("#") <= P[p]["tags"]
    assert r["x"]["hashtags"].startswith("#TestNetwork #joinnetwork") and r["x"]["caption"].endswith(".")


def test_no_generator_routes(boss):
    assert boss.c.post(f"/api/ws/{boss.ws()}/ai", json={"task":"caption"}).status_code in (404,405)
    boss.no(404, "GET", "/admin/ai")
    boss.no(400, "PUT", "/admin/settings", json={"ai":{"provider":"openai"}})

def test_no_secrets_in_the_audit_log(boss):
    with session() as s:
        t = " ".join(f"{a.target} {a.result}" for a in s.scalars(select(Audit)))
    assert "a" * 30 not in t and PW not in t


def test_backup_and_restore(boss, tmp_path):
    n = boss.ok("POST", "/admin/backup")["name"]
    boss.no(404, "GET", "/admin/backup/..%2Fstudio.db")
    import subprocess
    import sys
    env = {**__import__("os").environ, "STUDIO_DATA": str(tmp_path / "new")}
    r = subprocess.run([sys.executable, "-m", "studio", "restore", str(config.BACKUPS / n)], env=env, capture_output=True, text=True, cwd=config.ROOT)
    assert r.returncode == 0, r.stderr
    code = """
from sqlalchemy import select, func
from studio import config, brand, security
from studio.db import session
from studio.models import *
with session() as s:
    print(s.scalar(select(func.count()).select_from(Post)), all(brand.intact(a) for a in s.scalars(select(Asset))), all((config.MEDIA / m.path).exists() for m in s.scalars(select(Media))),
          security.decrypt(s.scalar(select(Account.secret).where(Account.provider == 'discord').limit(1))).startswith('https://discord.com'))
"""
    out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, cwd=config.ROOT).stdout.split()
    with session() as s:
        from sqlalchemy import func
        assert out == [str(s.scalar(select(func.count()).select_from(Post))), "True", "True", "True"]
    bad = tmp_path / "bad.zip"
    with zipfile.ZipFile(bad, "w") as z:
        z.writestr("backup.json", "{}"), z.writestr("studio.db", "x"), z.writestr("../evil.txt", "x")
    with pytest.raises(SystemExit):
        backup.restore(bad)
