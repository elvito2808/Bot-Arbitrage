"""Loopback-only F06 browser fixture: actual policy, mailbox, queue and host reader."""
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
    from notification_schema import load_policy,revision
    from operations_reader import Operations
    from telegram_store import Store
    from metis_telegram import deliver
    from system_monitor import snapshot
    sys.path.insert(0,str(Path.cwd()/"tests"))
    from test_operations import worker_runner,INV
    import uvicorn
    root=Path(state);notifications=root/"notifications";notifications.mkdir()
    with_db=Store(root/"delivery.sqlite")
    with with_db.db:with_db.alert("service","INFO","Dry-Run",2,"private fixture message")
    deliver(with_db,lambda _:None);with_db.db.close()
    def projection():
        store=Store(root/"delivery.sqlite")
        try:
            return dict(invocation=INV,at=time.time(),revision=revision(load_policy(notifications,os.geteuid())),queued=store.db.execute("SELECT count(*) FROM queue").fetchone()[0],history=store.dashboard_history())
        finally:store.db.close()
    def read(w,_):
        return dict(worker_id=w,schema_version=1,events=[dict(id="d"*32,at=time.time()-1,code="quote_failed",block=None)])
    def monitor():return snapshot(runner=worker_runner,read=read)
    op=Operations(directory=notifications,owner=os.geteuid(),unit_read=lambda:dict(ActiveState="active",InvocationID=INV),projection=projection,monitor=monitor)
    class Control:
        def statuses(self):return False,[unavailable(w) for w in UNITS]
        def finance(self,m):return {"result":"unavailable"}
        def telemetry(self,m):return {"result":"unavailable"}
        def operations(self,m):
            r=op.dispatch(m)
            if m["action"]=="notifications_test" and r["result"]=="success":
                store=Store(root/"delivery.sqlite")
                try:
                    with store.db:
                        store.put("rate",0);store.test_alert(op.last_test(),time.time())
                    deliver(store,lambda body:None) # never sends an external message
                finally:store.db.close()
            return r
    provision(root,"local-operations-browser-password")
    uvicorn.run(create_app(Settings(ORIGIN,root,Path.cwd()/"web/frontend/dist"),control=Control()),host="127.0.0.1",port=8765,access_log=False)
def test():
    from playwright.sync_api import sync_playwright,expect
    with tempfile.TemporaryDirectory() as state:
        server=subprocess.Popen([str(Path.cwd()/".web-venv/bin/python"),"-m","web.tests.browser_operations",state],stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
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
                page.goto(ORIGIN);page.get_by_label("Password").fill("local-operations-browser-password")
                page.get_by_role("button",name="Sign in").click()
                page.get_by_role("link",name="Notifications").click()
                expect(page.get_by_text("Applied",exact=True)).to_be_visible(timeout=10000)
                expect(page.get_by_label("Arbitrage opportunities")).to_be_checked()
                page.get_by_label("Arbitrage opportunities").uncheck()
                page.get_by_role("button",name="Save preferences").click()
                page.get_by_role("button",name="Cancel").click()
                page.get_by_role("button",name="Save preferences").click()
                page.get_by_role("button",name="Confirm save").click()
                expect(page.get_by_role("status").filter(has_text="Preferences saved")).to_be_visible()
                expect(page.get_by_label("Arbitrage opportunities")).not_to_be_checked()
                page.get_by_role("button",name="Send test notification").click()
                page.get_by_role("button",name="Confirm test").click()
                expect(page.get_by_role("status").filter(has_text="Test request accepted")).to_be_visible()
                expect(page.get_by_text("Last test requested",exact=False)).to_contain_text("sent")
                expect(page.get_by_role("button",name="Send test notification")).to_be_disabled()
                page.get_by_label("Event",exact=True).select_option("test")
                expect(page.get_by_role("cell",name="test",exact=True)).to_have_count(1)
                expect(page.get_by_text("private fixture message")).to_have_count(0)
                page.get_by_role("link",name="System Monitor").click()
                expect(page.get_by_role("heading",name="Host resources")).to_be_visible()
                expect(page.get_by_text("Telegram companion",exact=True)).to_be_visible(timeout=10000)
                expect(page.get_by_text("quote failed",exact=True)).to_have_count(4)
                expect(page.get_by_text("Synchronized",exact=True)).to_be_visible()
                page.set_viewport_size({"width":390,"height":844})
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
                assert not errors,errors
                browser.close()
            print("F06 browser PASS: preferences, confirmation, fixed test delivery, cooldown, history filter, real host metrics, services, errors, mobile")
        finally:
            server.terminate();server.wait(timeout=10)
            error=server.stderr.read().decode()
            if "Traceback" in error:print(error)
if __name__=="__main__":
    fixture(sys.argv[1]) if len(sys.argv)>1 else test()
