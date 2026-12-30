"""Real browser against fresh local service, including phone-size viewport, designer export and persistence."""
import os,sys,tempfile,subprocess,socket,time
from pathlib import Path
from playwright.sync_api import sync_playwright,expect

ROOT=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as d:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0));port=sock.getsockname()[1]
    env={**os.environ,"STUDIO_DATA":d,"STUDIO_PORT":str(port),"STUDIO_WORKER":"off","STUDIO_HOST":"127.0.0.1","STUDIO_PUBLIC_URL":""}
    log=Path(d)/"server.log"
    with log.open("w",encoding="utf-8") as out:
        proc=subprocess.Popen([sys.executable,"-m","studio","run"],cwd=ROOT,env=env,stdout=out,stderr=out)
        try:
            code=Path(d)/"setup-code.txt"
            for _ in range(150):
                if code.exists():break
                if proc.poll() is not None:raise RuntimeError(log.read_text())
                time.sleep(.2)
            assert code.exists(),log.read_text()
            with sync_playwright() as pw:
                b=pw.chromium.launch(headless=True);page=b.new_page(viewport={"width":1366,"height":900},accept_downloads=True)
                errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                url=f"http://127.0.0.1:{port}"
                page.goto(url);expect(page.get_by_role("heading",name="Set up UGN Marketing")).to_be_visible()
                page.get_by_label("Setup code").fill(code.read_text().strip())
                page.get_by_label("Community or business name").fill("Studio Smoke")
                page.get_by_label("Your name").fill("Tester")
                page.get_by_label("Username").fill("tester")
                page.get_by_label("Password").fill("secure test password")
                page.get_by_role("button",name="Create my account").click()
                expect(page.get_by_role("heading",name="Studio Smoke",exact=True)).to_be_visible()
                for name,heading in [("Calendar","Calendar"),("Posts","Posts"),("Campaigns","Campaigns"),("Ad designer","Ad designer"),("Video studio","Video"),("Library","Library"),("Partners and brand","Brand and partners"),("Links and QR","Links and QR"),("Reports","Reports"),("Knowledge","Knowledge"),("Admin","Admin")]:
                    page.get_by_role("navigation").get_by_role("link",name=name,exact=True).click()
                    expect(page.get_by_role("heading",name=heading,exact=True)).to_be_visible()
                page.get_by_role("navigation").get_by_role("link",name="Ad designer",exact=True).click()
                page.get_by_role("button",name="Use Community announcement").click()
                page.get_by_label("Name",exact=True).fill("Preview artwork")
                page.get_by_role("button",name="Start",exact=True).click()
                expect(page.get_by_role("heading",name="Preview artwork")).to_be_visible()
                page.get_by_role("button",name="Check and export").click()
                expect(page.get_by_role("img",name="The finished picture")).to_be_visible()
                page.get_by_role("button",name="Export to the library").click()
                expect(page.get_by_role("link",name="Download",exact=True)).to_be_visible()
                with page.expect_download() as download:
                    page.get_by_role("link",name="Download",exact=True).click()
                assert download.value.suggested_filename.endswith(".png")
                page.get_by_role("link",name="Open in the library").click()
                expect(page.get_by_role("heading",name="Library",exact=True)).to_be_visible()
                page.set_viewport_size({"width":390,"height":844})
                page.goto(url)
                expect(page.get_by_role("heading",name="Studio Smoke",exact=True)).to_be_visible()
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+2"),"mobile layout overflow"
                page.get_by_role("button",name="Menu",exact=True).click()
                page.get_by_role("navigation").get_by_role("link",name="Calendar",exact=True).click()
                expect(page.get_by_role("heading",name="Calendar",exact=True)).to_be_visible()
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+2"),"calendar mobile overflow"
                assert not errors,errors
                b.close()
        finally:
            proc.terminate()
            try:proc.wait(timeout=10)
            except subprocess.TimeoutExpired:proc.kill()
    print("Browser smoke passed fresh account, all studio pages, real artwork PNG and mobile calendar.")
