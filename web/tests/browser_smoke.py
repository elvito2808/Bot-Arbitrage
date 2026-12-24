"""Optional local browser smoke (requires Playwright and local Chromium). Run from repo root.
Uses temporary fixture administrator and loopback server only.
"""
import os
from pathlib import Path
import subprocess
import tempfile
import time
from urllib.request import urlopen
from playwright.sync_api import sync_playwright

root = Path.cwd()
python = str(root/".web-venv/bin/python")
with tempfile.TemporaryDirectory() as state:
    secret = "local-browser-fixture-password"
    subprocess.run([python,"-c","from web.backend.auth import provision; from pathlib import Path; import sys; provision(Path(sys.argv[1]), sys.argv[2])",state,secret],check=True)
    env = dict(os.environ,DASHBOARD_STATE_DIR=state,DASHBOARD_ORIGIN="http://127.0.0.1:8765")
    server = subprocess.Popen([python,"-m","web.backend"],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
    try:
        for i in range(50):
            try:
                with urlopen("http://127.0.0.1:8765/api/v1/health",timeout=1) as r:
                    if r.status==200: break
            except Exception:
                time.sleep(.15)
        else: raise RuntimeError("local dashboard did not start")
        with sync_playwright() as p:
            b=p.chromium.launch(executable_path=os.environ.get("DASHBOARD_TEST_CHROMIUM"),headless=True,args=["--no-sandbox","--disable-dev-shm-usage","--disable-background-networking"])
            desktop=b.new_context(viewport={"width":1440,"height":920},service_workers="block")
            desktop.route("**/*",lambda route:route.continue_() if route.request.url.startswith("http://127.0.0.1:8765/") else route.abort())
            page=desktop.new_page()
            errors=[]
            page.on("pageerror",lambda e: errors.append(str(e)))
            page.goto("http://127.0.0.1:8765/")
            page.get_by_label("Password").fill(secret); page.get_by_role("button",name="Sign in").click()
            page.get_by_role("heading",name="Dashboard",exact=True).wait_for()
            page.get_by_text("NetSwap",exact=True).first.wait_for()
            if os.environ.get("DASHBOARD_TEST_SCREENSHOTS"):
                page.screenshot(path=str(Path(os.environ["DASHBOARD_TEST_SCREENSHOTS"])/"dashboard-desktop.png"))
            for title in ["Workers","Configuration","Live Prices","Opportunities","Live Logs","Balances","Trade History","Connections","Notifications","System Monitor","Updates & Backup","Security"]:
                page.get_by_role("link",name=title,exact=False).click()
                page.locator("main h1").filter(has_text=title).wait_for()
            page.get_by_text("Authentication audit").wait_for()
            page.set_viewport_size({"width":390,"height":844})
            page.get_by_role("button",name="Toggle menu").click()
            page.get_by_role("link",name="Dashboard",exact=False).click()
            page.locator("main h1").filter(has_text="Dashboard").wait_for()
            if os.environ.get("DASHBOARD_TEST_SCREENSHOTS"):
                page.screenshot(path=str(Path(os.environ["DASHBOARD_TEST_SCREENSHOTS"])/"dashboard-mobile.png"))
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            page.get_by_role("button",name="Sign out").click()
            page.get_by_role("heading",name="Sign in",exact=True).wait_for()
            assert not errors,errors
            b.close()
            print("Local browser smoke: login, 13 panel navigation, mobile width and logout PASS")
    finally:
        server.terminate()
        _,err=server.communicate(timeout=10)
        print(err.decode()[-1500:])
