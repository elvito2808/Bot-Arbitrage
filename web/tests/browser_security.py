"""Private loopback, fixture credentials only. Exercise MFA UI and mobile Security."""
import os
from pathlib import Path
import subprocess
import tempfile
import time
from urllib.request import urlopen
from playwright.sync_api import sync_playwright
from web.backend.auth import provision, AuthStore, totp

root=Path.cwd()
password="fixture-only-browser-password"
seed=b"12345678901234567890"
with tempfile.TemporaryDirectory() as state:
    provision(Path(state),password)
    # Enroll against the preceding interval to avoid waiting for a real boundary.
    earlier=time.time()-60
    AuthStore(Path(state),clock=lambda:earlier).enroll(password,seed,totp(seed,int(earlier)//30))
    env=dict(os.environ,DASHBOARD_STATE_DIR=state,DASHBOARD_ORIGIN="http://127.0.0.1:8765",DASHBOARD_REQUIRE_MFA="1")
    server=subprocess.Popen([str(root/".web-venv/bin/python"),"-m","web.backend"],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
    try:
        for i in range(50):
            try:
                with urlopen("http://127.0.0.1:8765/api/v1/health",timeout=1) as r:
                    if r.status==200:break
            except Exception:time.sleep(.15)
        else:raise RuntimeError("Server not ready")
        with sync_playwright() as p:
            b=p.chromium.launch(executable_path=os.environ.get("DASHBOARD_TEST_CHROMIUM"),args=["--no-sandbox","--disable-dev-shm-usage","--disable-background-networking"])
            ctx=b.new_context(viewport={"width":390,"height":844},service_workers="block")
            ctx.route("**/*",lambda route:route.continue_() if route.request.url.startswith("http://127.0.0.1:8765/") else route.abort())
            page=ctx.new_page()
            errors=[]
            page.on("pageerror",lambda e: errors.append(str(e)))
            page.goto("http://127.0.0.1:8765/security")
            page.get_by_label("Password").fill(password)
            page.get_by_role("button",name="Sign in").click()
            page.get_by_role("alert").wait_for()
            page.get_by_label("Password").fill(password)
            page.get_by_label("Authenticator code").fill(totp(seed,int(time.time())//30))
            page.get_by_role("button",name="Sign in").click()
            page.get_by_text("Enabled · authenticator").wait_for()
            page.get_by_text("Current session",exact=True).last.wait_for()
            page.get_by_text("Available for the authenticated session").wait_for()
            assert page.get_by_role("button",name="Verify for five minutes").count()==0
            assert page.get_by_text("Protected actions verified until").count()==0
            assert page.get_by_label("Authenticator code").count()==0
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            page.get_by_role("button",name="Sign out").click()
            page.get_by_role("heading",name="Sign in",exact=True).wait_for()
            assert not errors,errors
            b.close()
            print("F08 browser: password-only rejection, TOTP login, mobile Security, logout PASS")
    finally:
        server.terminate()
        _,err=server.communicate(timeout=10)
        print(err.decode()[-1500:])
