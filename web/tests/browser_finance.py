"""Loopback-only F05 integration using actual read-only SQLite projection."""
from pathlib import Path
import os,subprocess,sys,tempfile,time
from urllib.request import urlopen
ORIGIN="http://127.0.0.1:8765"

def fixture(state):
    sys.path.insert(0,str(Path.cwd()/"tests"))
    from test_finance import populate,reader
    from control_protocol import UNITS
    from web.backend.control import unavailable
    from web.backend.app import create_app
    from web.backend.auth import provision
    from web.backend.settings import Settings
    import uvicorn
    root=Path(state);history=populate(root,time.time())
    source,_,_=reader(history,time.time())
    class Control:
        def statuses(self):return False,[unavailable(w) for w in UNITS]
        def finance(self,m):return source.dispatch(m)
        def telemetry(self,m):return {"result":"unavailable"}
    provision(root,"local-finance-browser-password")
    uvicorn.run(create_app(Settings(ORIGIN,root,Path.cwd()/"web/frontend/dist"),control=Control()),host="127.0.0.1",port=8765,access_log=False)

def test():
    from playwright.sync_api import sync_playwright,expect
    with tempfile.TemporaryDirectory() as state:
        server=subprocess.Popen([str(Path.cwd()/".web-venv/bin/python"),"-m","web.tests.browser_finance",state],stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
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
                page.goto(ORIGIN);page.get_by_label("Password").fill("local-finance-browser-password")
                page.get_by_role("button",name="Sign in").click()
                expect(page.get_by_text("-0.125 USDT",exact=True).first).to_be_visible(timeout=10000)
                page.get_by_role("link",name="Opportunities").click()
                expect(page.get_by_text("Candidate evaluated",exact=True)).to_be_visible()
                expect(page.get_by_text("Below threshold",exact=True)).to_be_visible()
                page.get_by_label("Direction").select_option("sell")
                expect(page.get_by_text("Candidate evaluated",exact=True)).to_have_count(0)
                page.get_by_role("link",name="Balances").click()
                expect(page.get_by_text("12.123456789012345678",exact=True).first).to_be_visible()
                expect(page.get_by_text("Below reserve",exact=True).first).to_be_visible()
                page.get_by_role("button",name="Normal",exact=True).click()
                expect(page.get_by_text("12.123456789012345678",exact=True)).to_have_count(1)
                page.get_by_role("link",name="Trade History").click()
                expect(page.get_by_text("Hypothetical fill",exact=True).first).to_be_visible()
                page.get_by_role("button",name="Normal",exact=True).click()
                expect(page.get_by_text("ACTIVE",exact=True).last).to_be_visible()
                page.get_by_label("Status").select_option("COMPLETE")
                expect(page.locator("details.trade-detail")).to_have_count(1)
                page.locator("details.trade-detail summary").click()
                expect(page.get_by_text("order-1",exact=True)).to_be_visible()
                with page.expect_download() as downloaded:page.get_by_role("button",name="Download filtered CSV (max 500)").click()
                assert downloaded.value.suggested_filename=="normal-trades.csv"
                data=Path(downloaded.value.path()).read_text()
                assert "order-1" in data and "DO_NOT_EXPOSE" not in data and "Dry-Run" not in data
                page.set_viewport_size({"width":390,"height":844})
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
                assert not errors,errors
                browser.close()
            print("F05 browser PASS: dashboard, directions, balance mode separation, trade filters/detail, CSV and mobile")
        finally:
            server.terminate();server.wait(timeout=10)
            error=server.stderr.read().decode()
            if "Traceback" in error:print(error)
if __name__=="__main__":
    fixture(sys.argv[1]) if len(sys.argv)>1 else test()
