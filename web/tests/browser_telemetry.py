"""Loopback-only real frontend/API test. All observations and actions are fixtures."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen

ORIGIN="http://127.0.0.1:8765"


def fixture(state):
    from control_protocol import UNITS
    from web.backend.app import create_app
    from web.backend.auth import provision
    from web.backend.settings import Settings
    from web.backend.telemetry import validate
    from telemetry_schema import observation, with_deviation
    from web.backend.control import unavailable
    import uvicorn
    class Control:
        def statuses(self):return False,[unavailable(w) for w in UNITS]
        def telemetry(self,m):
            w=m["worker"];now=time.time()
            if m["action"]=="live_logs":
                return validate(m,dict(result="success",worker=w,available=True,page=m["page"],more=False,
                   events=[dict(id="b"*32,at=now-1,code="cycle_report",block=123,lines=["Starting arbitrage check cycle","No Arbitrage"]),
                           dict(id="c"*32,at=now-2,code="quote_failed",block=None,cycle=3,stage="dex_quote",detail="timeout",duration_ms=5000)]+
                          [dict(id=f"{i:032x}",at=now-100-i,code="quote",block=123) for i in range(10)]))
            if m["action"] in ("connection_probe","connection_select"):return {"result":"success"}
            q=dict(venue="DEX",base="WCRO",quote="USDC",amount="500",buy_price="0.032615072",sell_price="0.032494834",
                   buy_cost="16.307536",sell_revenue="16.247417",reserve_base="3440439",reserve_quote="112003",fee_bps=17,
                   block=123,block_hash="0x"+"d"*64,observed_at=now-1,expires_at=now+2,latency_ms=200,router="matched")
            rows=[with_deviation(q)] if w=="cronos_mmfinance_v2" else []
            h=observation("RPC","success",now,chain_id=25,block=123,source="quote_cycle",latency_ms=200)
            return validate(m,dict(result="success",worker=w,server_time=now,state="active" if rows else "inactive",
                mode="Read-only" if w!="metis_netswap" else "Dry-Run",price_state="fresh" if rows else "unknown",
                permissions="unknown",quotes=rows,last_at=now-1 if rows else None,applied="a"*64 if rows else None,health=[h],slot="primary",
                backup_available=True,selection_revision="b"*64,revision="c"*64,can_select=not rows,probe=None))
    provision(Path(state),"local-fixture-telemetry-password")
    uvicorn.run(create_app(Settings(ORIGIN,Path(state),Path.cwd()/"web/frontend/dist"),control=Control()),host="127.0.0.1",port=8765,access_log=False)


def test():
    from playwright.sync_api import sync_playwright,expect
    with tempfile.TemporaryDirectory() as state:
        server=subprocess.Popen([str(Path.cwd()/".web-venv/bin/python"),"-m","web.tests.browser_telemetry",state],stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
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
                offline=[False]
                def route(r):
                    if not r.request.url.startswith(ORIGIN+"/") or offline[0] and "/live/" in r.request.url:r.abort()
                    else:r.continue_()
                context.route("**/*",route)
                page=context.new_page();errors=[]
                page.on("pageerror",lambda e:errors.append(str(e)))
                page.goto(ORIGIN);page.get_by_label("Password").fill("local-fixture-telemetry-password")
                page.get_by_role("button",name="Sign in").click()
                page.get_by_role("link",name="Live Prices").click()
                expect(page.get_by_text("0.032615072",exact=True)).to_be_visible(timeout=10000)
                expect(page.get_by_text("Router matched (worker-reported)",exact=True)).to_be_visible()
                offline[0]=True
                expect(page.get_by_text("Last known · not current",exact=True)).to_be_visible(timeout=5000)
                expect(page.get_by_text("0.032615072",exact=True)).to_be_visible()
                offline[0]=False
                expect(page.get_by_text("0.032615072",exact=True)).to_be_visible(timeout=10000)
                page.get_by_role("link",name="Live Logs").click()
                expect(page.get_by_text("DEX quote unavailable",exact=True)).to_have_count(4)
                expect(page.locator(".log-scroll tbody tr")).to_have_count(20)
                expect(page.locator("pre.cycle-lines")).to_have_count(4)
                expect(page.get_by_text("Timeout / read budget",exact=True)).to_have_count(4)
                page.get_by_label("Severity").select_option("WARNING")
                expect(page.get_by_text("DEX quote observed",exact=True)).to_have_count(0)
                page.get_by_label("Search").fill("nothing matches")
                expect(page.get_by_text("No matching recorded events.")).to_be_visible()
                page.get_by_label("Search").fill("")
                with page.expect_download() as downloaded:page.get_by_role("button",name="Download displayed CSV").click()
                assert downloaded.value.suggested_filename=="worker-logs.csv"
                page.get_by_role("link",name="Connections").click()
                expect(page.get_by_text("Selected RPC:",exact=False)).to_have_count(4)
                expect(page.get_by_role("button",name="Select backup")).to_have_count(4)
                expect(page.get_by_role("button",name="Select backup").nth(1)).to_be_disabled()
                page.get_by_role("button",name="Select backup").first.click()
                expect(page.get_by_role("alertdialog")).to_be_visible()
                page.get_by_role("button",name="Cancel").click()
                page.get_by_role("button",name="Test public connection").first.click()
                expect(page.get_by_role("status").filter(has_text="Probe completed.")).to_be_visible()
                page.set_viewport_size({"width":390,"height":844})
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
                assert not errors,errors
                browser.close()
            print("F04 browser PASS: prices, expiry, disconnect/reconnect, 20 logs/multiline/filters/CSV, connection controls, mobile")
        finally:
            server.terminate()
            try:server.wait(timeout=5)
            except subprocess.TimeoutExpired:server.kill();server.wait()
            if server.returncode not in (0,-15):print(server.stderr.read().decode()[-2000:])

if __name__=="__main__":
    if len(sys.argv)>1:fixture(sys.argv[1])
    else:test()
