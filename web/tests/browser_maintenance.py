"""Loopback-only F07 test using real queue and fixture vault/release pointers."""
from pathlib import Path
import os,subprocess,sys,tempfile,time
from urllib.request import urlopen
ORIGIN="http://127.0.0.1:8765"

def fixture(state):
    from control_protocol import UNITS
    from web.backend.control import unavailable
    from web.backend.app import create_app
    from web.backend.auth import provision
    from web.backend.settings import Settings
    from maintenance_queue import Queue
    from maintenance_schema import revision
    from maintenance_admin import Admin
    from maintenance_vault import Vault
    from release_manager import Releases
    from contextlib import nullcontext
    sys.path.insert(0,str(Path.cwd()/"tests"))
    from test_maintenance import fixture_data,fixture_slot,SHA_A,SHA_B
    import uvicorn
    root=Path(state);q=root/"catalog";q.mkdir(mode=0o700);v=root/"vault";v.mkdir(mode=0o700);data=root/"host";fixture_data(data)
    releases=root/"releases";releases.mkdir();fixture_slot(releases,SHA_A);fixture_slot(releases,SHA_B)
    queue=Queue(q,os.geteuid());vault=Vault(v,data,os.geteuid())
    manager=Releases(releases,os.geteuid(),runner=lambda *_:None,guard=lambda:nullcontext(),layout=lambda:None)
    admin=Admin(queue,vault,manager,lambda:nullcontext(),lambda:SHA_A)
    def execute(op,target=None):
        msg=queue.dispatch(dict(action="maintenance_request",expected=revision(queue.read()),operation=op,target=target))
        assert admin.execute(msg["id"],msg["id"])=="success"
    # Real staged pointer and backup fixture, no real host or remote GitHub.
    execute("check");execute("test",SHA_A);execute("activate",SHA_A)
    admin.check=lambda:SHA_B;execute("check");execute("test",SHA_B);execute("activate",SHA_B)
    class Control:
        def statuses(self):return False,[unavailable(w) for w in UNITS]
        def finance(self,m):return {"result":"unavailable"}
        def telemetry(self,m):return {"result":"unavailable"}
        def operations(self,m):return {"result":"unavailable"}
        def maintenance(self,m):return queue.dispatch(m)
    provision(root,"local-maintenance-browser-password")
    uvicorn.run(create_app(Settings(ORIGIN,root,Path.cwd()/"web/frontend/dist"),control=Control()),host="127.0.0.1",port=8765,access_log=False)
def test():
    from playwright.sync_api import sync_playwright,expect
    with tempfile.TemporaryDirectory() as state:
        server=subprocess.Popen([str(Path.cwd()/".web-venv/bin/python"),"-m","web.tests.browser_maintenance",state],stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
        try:
            for _ in range(60):
                try:
                    with urlopen(ORIGIN+"/api/v1/health",timeout=1) as r:
                        if r.status==200:break
                except Exception:time.sleep(.15)
            else:raise RuntimeError("Fixture unavailable")
            with sync_playwright() as p:
                browser=p.chromium.launch(executable_path=os.environ.get("DASHBOARD_TEST_CHROMIUM","/usr/bin/chromium"),headless=True,args=["--no-sandbox","--disable-dev-shm-usage","--disable-background-networking"])
                context=browser.new_context(viewport={"width":1440,"height":920},service_workers="block")
                context.route("**/*",lambda r:r.continue_() if r.request.url.startswith(ORIGIN+"/") else r.abort())
                page=context.new_page();errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                page.goto(ORIGIN);page.get_by_label("Password").fill("local-maintenance-browser-password");page.get_by_role("button",name="Sign in").click()
                page.get_by_role("link",name="Updates & Backup").click()
                expect(page.get_by_text("bbbbbbbbbbbb",exact=True).first).to_be_visible(timeout=10000)
                page.get_by_role("button",name="Request rollback").click()
                expect(page.get_by_role("alertdialog")).to_be_visible()
                page.get_by_role("button",name="Cancel",exact=True).click()
                page.get_by_role("button",name="Request rollback").click()
                page.get_by_role("button",name="Confirm request").click()
                expect(page.get_by_role("status").filter(has_text="Nothing has been installed")).to_be_visible()
                expect(page.get_by_role("button",name="Cancel pending request")).to_be_visible()
                assert os.readlink(Path(state)/"releases/current")=="versions/"+"b"*40
                page.get_by_role("button",name="Cancel pending request").click();page.get_by_role("button",name="Confirm request").click()
                expect(page.get_by_role("status").filter(has_text="cancelled")).to_be_visible()
                page.get_by_role("button",name="Request recovery").first.click();page.get_by_role("button",name="Confirm request").click()
                expect(page.get_by_role("status").filter(has_text="Nothing has been installed")).to_be_visible()
                expect(page.get_by_text("PRIVATE-FIXTURE")).to_have_count(0)
                assert not list((Path(state)/"vault").glob("recovery-*"))
                page.set_viewport_size({"width":390,"height":844})
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
                assert not errors,errors;browser.close()
            print("F07 browser PASS: versions, test results, backup metadata, confirmation, cancel, rollback/recovery request-only, mobile")
        finally:
            server.terminate();server.wait(timeout=10)
            error=server.stderr.read().decode()
            if "Traceback" in error:print(error)
if __name__=="__main__":
    fixture(sys.argv[1]) if len(sys.argv)>1 else test()
