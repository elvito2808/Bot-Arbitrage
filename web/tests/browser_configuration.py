"""Loopback browser acceptance, real config store with isolated files/fake units."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen


def fixture(state):
    # Test-only union of both existing locked environments (same Python version).
    # No production import of the core from the dashboard process.
    sys.path.append(str(Path.cwd()/".venv/lib/python3.12/site-packages"))
    sys.path.insert(0,str(Path.cwd()/"tests"))
    from test_worker_broker import FakeSystem
    from contextlib import nullcontext
    from unittest.mock import Mock
    from worker_broker import Broker
    from control_protocol import UNITS
    from settings_store import SettingsStore
    from web.backend.app import create_app
    from web.backend.auth import provision
    from web.backend.settings import Settings
    from web.backend.configuration import validate_response
    import uvicorn
    root=Path(state)
    peers=root/"peers";peers.mkdir()
    history=root/"history";history.mkdir(mode=0o700)
    net=root/"service.json";net.write_text('{"mode":"Dry-Run"}')
    system=FakeSystem()
    netswap=Mock(mode=Mock(return_value="Dry-Run"),approved=Mock(return_value="Dry-Run"),intent=Mock(return_value=False))
    broker=Broker(system=system,netswap=netswap,locks=lambda _:nullcontext())
    store=SettingsStore(broker,net_path=net,peer_dir=peers,history=history,
                        owner=os.geteuid(),net_guard=lambda _:nullcontext())
    class Control:
        def statuses(self): return True,[broker.status(w) for w in UNITS]
        def configuration(self,message): return validate_response(message["scope"],store.dispatch(message))
    provision(root,"local-fixture-configuration-password")
    uvicorn.run(create_app(Settings("http://127.0.0.1:8765",root,Path.cwd()/"web/frontend/dist"),
                            control=Control()),host="127.0.0.1",port=8765,access_log=False)


def test():
    from playwright.sync_api import sync_playwright,expect
    with tempfile.TemporaryDirectory() as state:
        server=subprocess.Popen([str(Path.cwd()/".web-venv/bin/python"),"-m","web.tests.browser_configuration",state],
                                stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
        try:
            for _ in range(70):
                try:
                    with urlopen("http://127.0.0.1:8765/api/v1/health",timeout=1) as r:
                        if r.status==200:break
                except Exception:time.sleep(.15)
            else:raise RuntimeError("configuration fixture not started")
            with sync_playwright() as p:
                browser=p.chromium.launch(executable_path=os.environ.get("DASHBOARD_TEST_CHROMIUM"),
                    headless=True,args=["--no-sandbox","--disable-dev-shm-usage","--disable-background-networking"])
                context=browser.new_context(viewport={"width":1440,"height":920},service_workers="block")
                context.route("**/*",lambda route:route.continue_() if route.request.url.startswith("http://127.0.0.1:8765/") else route.abort())
                page=context.new_page();errors=[]
                page.on("pageerror",lambda e:errors.append(str(e)))
                page.goto("http://127.0.0.1:8765/")
                page.get_by_label("Password").fill("local-fixture-configuration-password")
                page.get_by_role("button",name="Sign in").click()
                page.get_by_role("link",name="Configuration",exact=False).click()
                interval=page.locator("#setting-interval")
                expect(interval).to_have_value("5")
                initial=page.locator(".config-meta code").first.inner_text()
                page.get_by_role("button",name="Back up saved settings").click()
                page.get_by_role("button",name="Confirm backup").click()
                expect(page.get_by_role("status")).to_contain_text("Backup verified")
                interval.fill("13")
                page.get_by_role("button",name="Review changes (1)").click()
                expect(page.get_by_role("alertdialog")).to_contain_text("13")
                page.get_by_role("button",name="Cancel",exact=True).click()
                expect(page.locator(".config-meta code").first).to_have_text(initial)
                page.get_by_role("button",name="Review changes (1)").click()
                page.get_by_role("button",name="Confirm save").click()
                expect(page.get_by_role("status")).to_contain_text("Configuration saved")
                expect(interval).to_have_value("13")
                page.get_by_role("button",name="MMFinance Cronos").click()
                expect(page.locator("#setting-interval")).to_have_value("13")
                expect(page.locator("#setting-interval")).to_be_disabled()
                page.get_by_label("Inherit Quote interval").uncheck()
                page.locator("#setting-interval").fill("7")
                page.locator("#setting-amount").fill("501.25")
                page.get_by_role("button",name="Review changes (2)").click()
                page.get_by_role("button",name="Confirm save").click()
                expect(page.get_by_role("status")).to_contain_text("Configuration saved")
                expect(page.locator("#setting-amount")).to_have_value("501.25")
                page.get_by_role("button",name="Preview",exact=True).click()
                expect(page.get_by_text("Compare ",exact=False)).to_be_visible()
                page.get_by_role("button",name="Review restore").click()
                page.get_by_role("button",name="Confirm restore").click()
                expect(page.get_by_role("status")).to_contain_text("Previous settings restored")
                expect(page.locator("#setting-interval")).to_have_value("13")
                expect(page.locator("#setting-interval")).to_be_disabled()
                expect(page.locator("#setting-amount")).to_have_value("500.000000000000000000")
                for name,field in [("NetSwap Metis","mode"),("QuickSwap Polygon","amount"),("Ubeswap Celo","amount")]:
                    page.get_by_role("button",name=name).click()
                    expect(page.locator("#setting-"+field)).to_be_visible()
                    if field=="mode":expect(page.locator("#setting-mode")).to_be_disabled()
                page.set_viewport_size({"width":390,"height":844})
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
                if os.environ.get("DASHBOARD_TEST_SCREENSHOTS"):
                    page.screenshot(path=str(Path(os.environ["DASHBOARD_TEST_SCREENSHOTS"])/"configuration-mobile.png"))
                page.get_by_role("button",name="Toggle menu").click()
                page.get_by_role("link",name="Security",exact=False).click()
                expect(page.get_by_text("configuration.cronos_mmfinance_v2.config_restore",exact=True).first).to_be_visible()
                assert not errors,errors
                browser.close()
            print("F03 browser PASS: all five scopes, inherit/override, backup, cancel, save, preview, restore, policy lock, audit, mobile")
        finally:
            server.terminate()
            _,err=server.communicate(timeout=10)
            print(err.decode()[-1500:])


if __name__=="__main__":
    fixture(sys.argv[1]) if len(sys.argv)>1 else test()
