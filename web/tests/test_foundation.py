import os
from pathlib import Path
import tempfile
import unittest

from fastapi.testclient import TestClient
from web.backend.app import create_app
from web.backend.auth import MAX_ATTEMPTS, provision
from web.backend.registry import PANELS
from web.backend.settings import Settings

ORIGIN = "https://bot.example.test"
PASSWORD = "fixture-only-long-password"
COOKIE = "__Host-bot_session"
ROOT = Path(__file__).resolve().parents[2]


class FoundationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.state = Path(self.temp.name)
        self.now = 1800000000
        provision(self.state, PASSWORD)
        self.config = Settings(ORIGIN, self.state, ROOT / "web/frontend/dist", 60, 120)
        self.app = create_app(self.config, clock=lambda: self.now)
        self.client = TestClient(self.app, base_url=ORIGIN)
        self.addCleanup(self.client.close)

    def signin(self, password=PASSWORD, **kwargs):
        return self.client.post("/api/v1/auth/login",
                                json={"username": "admin", "password": password},
                                headers={"Origin": ORIGIN}, **kwargs)

    def test_unauthenticated_data_and_control_denied(self):
        for path in ("/overview", "/workers", "/workers/metis_netswap", "/auth/session", "/audit", "/panels"):
            self.assertEqual(self.client.get("/api/v1"+path).status_code, 401, path)
        self.assertEqual(self.client.get("/api/v1/health").json(),
                         {"status": "ok", "phase": "F08", "engine_connected": False})
        self.assertEqual(self.client.post("/api/v1/workers/metis_netswap/actions",
                                          headers={"Origin": ORIGIN}, json={"action": "start","expected":"a"*64}).status_code, 401)
        self.assertEqual(self.client.get("/docs").status_code, 404)

    def test_login_cookie_csrf_logout_and_revocation(self):
        result = self.signin()
        self.assertEqual(result.status_code, 200)
        for flag in ("HttpOnly", "Secure", "SameSite=strict", "Path=/"):
            self.assertIn(flag, result.headers["set-cookie"])
        token = self.client.cookies[COOKIE]
        csrf = result.json()["csrf_token"]
        self.assertNotIn(token, result.text)
        self.assertEqual(self.client.get("/api/v1/auth/session").json()["csrf_token"], csrf)
        self.assertEqual(self.client.post("/api/v1/auth/logout",
            headers={"Origin": ORIGIN}).status_code, 403)
        self.assertEqual(self.client.post("/api/v1/auth/logout",
            headers={"Origin": "https://evil.test", "X-CSRF-Token": csrf}).status_code, 403)
        self.assertEqual(self.client.post("/api/v1/auth/logout",
            headers={"Origin": ORIGIN,"X-CSRF-Token": csrf}).status_code, 200)
        self.client.cookies.set(COOKIE, token, domain="bot.example.test", path="/")
        self.assertEqual(self.client.get("/api/v1/auth/session").status_code, 401)

    def test_login_requires_same_origin(self):
        for headers in ({}, {"Origin": "https://evil.test"}, {"Origin": "null"}):
            self.assertEqual(self.client.post("/api/v1/auth/login", headers=headers,
                json={"username":"admin","password":PASSWORD}).status_code, 403)

    def test_security_headers_and_host_restriction(self):
        response = self.client.get("/api/v1/health")
        self.assertIn("frame-ancestors 'none'", response.headers["content-security-policy"])
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(response.headers["strict-transport-security"],"max-age=31536000")
        self.assertEqual(self.client.get("/api/v1/health", headers={"Host":"evil.test"}).status_code, 400)

    def test_secrets_not_echoed_by_invalid_forms_or_audit(self):
        secret = "sentinel-sensitive-password"
        r = self.client.post("/api/v1/auth/login", headers={"Origin":ORIGIN},
                             json={"username":"admin","password":secret,"extra":secret})
        self.assertEqual(r.status_code,422)
        self.assertNotIn(secret,r.text)
        self.assertEqual(self.signin(secret).status_code,401)
        self.assertEqual(self.signin().status_code,200)
        text = self.client.get("/api/v1/audit").text
        self.assertNotIn(secret,text)
        self.assertNotIn(PASSWORD,text)
        self.assertIn("auth.login",text)
        self.assertIn("denied",text)

    def test_rate_limit_persists_across_app_restart(self):
        for _ in range(MAX_ATTEMPTS):
            self.assertEqual(self.signin("bad").status_code,401)
        fresh_app = create_app(self.config, clock=lambda:self.now)
        with TestClient(fresh_app,base_url=ORIGIN) as fresh:
            r=fresh.post("/api/v1/auth/login",headers={"Origin":ORIGIN},
                         json={"username":"admin","password":PASSWORD})
            self.assertEqual(r.status_code,429)
        self.now+=301
        self.assertEqual(self.signin().status_code,200)

    def test_session_idle_and_absolute_expiry(self):
        self.assertEqual(self.signin().status_code,200)
        self.now+=60
        self.assertEqual(self.client.get("/api/v1/auth/session").status_code,401)
        self.assertEqual(self.signin().status_code,200)
        self.now+=45
        self.assertEqual(self.client.get("/api/v1/auth/session").status_code,200)
        self.now+=45
        self.assertEqual(self.client.get("/api/v1/auth/session").status_code,200)
        self.now+=30
        self.assertEqual(self.client.get("/api/v1/auth/session").status_code,401)

    def test_catalog_exact_ids_and_null_not_fake_data(self):
        self.signin()
        overview=self.client.get("/api/v1/overview").json()
        self.assertEqual(len(overview["workers"]),4)
        self.assertIsNone(overview["running_count"])
        self.assertIsNone(overview["balances"])
        self.assertIsNone(overview["trades"])
        self.assertIsNone(overview["opportunities"])
        for worker in overview["workers"]:
            self.assertEqual(worker["state"],"unknown")
            self.assertIsNone(worker["observed_at"])
            self.assertFalse(worker["controls_available"])
        self.assertEqual(len(overview["workers"][0]["markets"]),2)
        self.assertEqual(self.client.get("/api/v1/workers/unknown").status_code,404)

    def test_twelve_routes_no_analytics_or_opportunities(self):
        self.signin()
        result=self.client.get("/api/v1/panels").json()
        self.assertEqual(len(result),12)
        self.assertNotIn("Opportunities",[p["label"] for p in result])
        self.assertEqual(self.client.get("/opportunities").status_code,404)
        self.assertNotIn("Analytics", [p["label"] for p in result])
        for route,_ in PANELS:
            r=self.client.get("/"+route)
            self.assertEqual(r.status_code,200 if (self.config.dist/"index.html").exists() else 503)
        self.assertEqual(self.client.get("/analytics").status_code,404)

    def test_large_body_rejected(self):
        result=self.client.post("/api/v1/auth/login", headers={"Origin":ORIGIN,"Content-Type":"application/json"},
                                content=b"x"*8193)
        self.assertEqual(result.status_code,413)

    def test_owner_provisioning_never_overwrites(self):
        with self.assertRaises(FileExistsError):
            provision(self.state,"another-long-password")
        self.assertEqual(self.signin().status_code,200)

    def test_insecure_origin_and_public_state_rejected(self):
        with self.assertRaises(ValueError):
            Settings("http://bot.example.test", self.state,self.config.dist)
        os.chmod(self.state/"web-dashboard.sqlite3",0o644)
        with self.assertRaises(ValueError):
            create_app(self.config)
