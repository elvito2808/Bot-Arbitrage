"""Loopback-only browser acceptance: real API/UI, explicitly fake systemd.
Requires local Playwright and Chromium. Run from repository root.
"""
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen


def fixture(state):
    from contextlib import nullcontext
    from unittest.mock import Mock
    from worker_broker import Broker
    from control_protocol import UNITS
    from web.backend.app import create_app
    from web.backend.auth import provision
    from web.backend.settings import Settings
    import uvicorn
    class FakeSystem:
        def __init__(self):
            self.rows = {worker:dict(LoadState="loaded",ActiveState="inactive",MainPID="0",
                                      InvocationID="",ActiveEnterTimestampMonotonic="0",
                                      UnitFileState="disabled",Result="success") for worker in UNITS}
            self.calls = []
            self.bad_stop = False
            self.counter = 0

        def show(self, worker):
            return dict(self.rows[worker])

        def command(self,worker,action):
            self.calls.append((worker,action))
            row = self.rows[worker]
            if action=="start":
                self.counter+=1
                row.update(ActiveState="active",MainPID="91",InvocationID=f"{self.counter:032x}",
                           ActiveEnterTimestampMonotonic="1000000")
            elif action=="stop":
                row.update(ActiveState="failed" if self.bad_stop else "inactive",MainPID="0",
                           Result="timeout" if self.bad_stop else "success")
            elif action in ("enable","disable"):
                row["UnitFileState"]="enabled" if action=="enable" else "disabled"
            else:
                raise AssertionError(action)

        def running(self,worker):
            self.command(worker,"start")
            self.calls.clear()
    system=FakeSystem()
    netswap=Mock(mode=Mock(return_value="Normal"), approved=Mock(return_value="Normal"),
                 intent=Mock(return_value=False), action=Mock(side_effect=AssertionError("No NetSwap mutation")))
    broker=Broker(system=system,netswap=netswap,locks=lambda _:nullcontext())
    class Control:
        def statuses(self):
            return True,[broker.status(w) for w in UNITS]
        def operate(self, worker, action, expected):
            return broker.operate(worker,action,expected)
    provision(Path(state),"local-fixture-control-password")
    uvicorn.run(create_app(Settings("http://127.0.0.1:8765",Path(state),Path.cwd()/"web/frontend/dist"),
                            control=Control()),host="127.0.0.1",port=8765,access_log=False)


def test():
    from playwright.sync_api import sync_playwright, expect
    with tempfile.TemporaryDirectory() as state:
        server=subprocess.Popen([str(Path.cwd()/".web-venv/bin/python"),"-m","web.tests.browser_control",state],
                                stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
        try:
            for _ in range(60):
                try:
                    with urlopen("http://127.0.0.1:8765/api/v1/health",timeout=1) as r:
                        if r.status==200: break
                except Exception:
                    time.sleep(.15)
            else: raise RuntimeError("fixture failed to start")
            with sync_playwright() as p:
                browser=p.chromium.launch(executable_path=os.environ.get("DASHBOARD_TEST_CHROMIUM"),
                    headless=True,args=["--no-sandbox","--disable-dev-shm-usage","--disable-background-networking"])
                context=browser.new_context(viewport={"width":1440,"height":920},service_workers="block")
                context.route("**/*",lambda route:route.continue_() if route.request.url.startswith("http://127.0.0.1:8765/") else route.abort())
                page=context.new_page()
                errors=[]
                page.on("pageerror",lambda e: errors.append(str(e)))
                page.goto("http://127.0.0.1:8765/")
                page.get_by_label("Password").fill("local-fixture-control-password")
                page.get_by_role("button",name="Sign in").click()
                page.get_by_role("link",name="Workers",exact=False).click()
                start=page.get_by_role("button",name="Start MMFinance",exact=True)
                expect(start).to_be_enabled()
                expect(page.get_by_role("button",name="Start NetSwap",exact=True)).to_have_count(0)
                expect(page.get_by_role("button",name="Select Dry-Run NetSwap",exact=True)).to_be_enabled()
                row=page.get_by_role("row").filter(has_text="MMFinance")
                start.click()
                page.get_by_role("button",name="Cancel",exact=True).click()
                expect(row).to_contain_text("inactive")
                for action,next_label,expected in [("Enable on boot","Disable on boot","Run"),
                    ("Start","Restart","active"),("Restart","Restart","active"),("Safe Stop","Start","inactive")]:
                    page.get_by_role("button",name=action+" MMFinance",exact=True).click()
                    page.get_by_role("button",name="Confirm "+action,exact=True).click()
                    expect(page.get_by_role("status").filter(has_text=action+" · MMFinance: verified.")).to_be_visible(timeout=10000)
                    expect(page.get_by_role("button",name=next_label+" MMFinance",exact=True)).to_be_enabled()
                    expect(row).to_contain_text(expected)
                expect(row).to_contain_text("Do not run")
                expect(page.get_by_role("row").filter(has_text="QuickSwap")).to_contain_text("inactive")
                page.set_viewport_size({"width":390,"height":844})
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
                page.get_by_role("button",name="Toggle menu").click()
                page.get_by_role("link",name="Security",exact=False).click()
                expect(page.get_by_text("worker.cronos_mmfinance_v2.stop",exact=True).first).to_be_visible()
                assert not errors,errors
                browser.close()
            print("F02 browser: cancel, boot intent, start, restart, safe stop, independence, Normal blocked, audit and mobile width PASS")
        finally:
            server.terminate()
            _,err=server.communicate(timeout=10)
            print(err.decode()[-1500:])


if __name__=="__main__":
    fixture(sys.argv[1]) if len(sys.argv)>1 else test()
