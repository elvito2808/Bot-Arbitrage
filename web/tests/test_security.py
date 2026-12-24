import concurrent.futures
import os
from unittest.mock import patch
from pathlib import Path
import tempfile
import unittest

from fastapi.testclient import TestClient
from web.backend.auth import AuthStore, provision, totp
from web.backend.app import create_app
from web.backend.settings import Settings

ORIGIN = "https://bot.example.test"
PASSWORD = "fixture-only-long-password"
SEED = b"12345678901234567890"

class SecurityTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.state = Path(temp.name)
        self.now = 1800000000
        provision(self.state,PASSWORD)
        self.store = AuthStore(self.state,clock=lambda:self.now,require_mfa=True)
        self.client = TestClient(create_app(Settings(ORIGIN,self.state,Path(__file__).resolve().parents[1]/"frontend/dist",require_mfa=True),clock=lambda:self.now),base_url=ORIGIN)
        self.addCleanup(self.client.close)

    def enroll(self):
        self.store.enroll(PASSWORD,SEED,totp(SEED,self.now//30))
        self.now += 30

    def sign_in(self,otp=None):
        return self.client.post("/api/v1/auth/login",json={"username":"admin","password":PASSWORD,"otp":otp},headers={"Origin":ORIGIN})

    def test_production_environment_defaults_to_mfa(self):
        for origin,control in ((ORIGIN,"0"),("http://127.0.0.1:8765","1")):
            with patch.dict(os.environ,{"DASHBOARD_ORIGIN":origin,"DASHBOARD_STATE_DIR":str(self.state),"DASHBOARD_CONTROL":control},clear=True):
                self.assertTrue(Settings.from_env().require_mfa)

    def test_rfc_vector_and_required_enrollment(self):
        self.assertEqual(totp(SEED,1),"287082")
        self.assertEqual(self.sign_in().status_code,401)
        self.enroll()
        self.assertEqual(self.sign_in().status_code,401)
        self.assertEqual(self.sign_in(totp(SEED,self.now//30)).status_code,200)
        self.assertTrue(self.client.get("/api/v1/auth/session").json()["mfa_enabled"])
        self.assertEqual(self.sign_in(totp(SEED,self.now//30)).status_code,401)
        self.assertNotIn(PASSWORD,self.client.get("/api/v1/audit").text)

    def test_enrollment_and_recovery_revoke_sessions(self):
        legacy=AuthStore(self.state,clock=lambda:self.now)
        token=legacy.login("admin",PASSWORD)[1]
        self.assertIsNotNone(legacy.session(token))
        self.enroll()
        self.assertIsNone(legacy.session(token))
        new=self.store.login("admin",PASSWORD,otp=totp(SEED,self.now//30))[1]
        with self.assertRaises(ValueError):
            self.store.enroll(PASSWORD,SEED,totp(SEED,self.now//30))
        self.store.enroll(PASSWORD,b"x"*20,totp(b"x"*20,self.now//30),replace=True)
        self.assertIsNone(self.store.session(new))

    def test_atomic_replay(self):
        self.enroll()
        code=totp(SEED,self.now//30)
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            outcomes=list(pool.map(lambda _:self.store.login("admin",PASSWORD,otp=code)[0],range(2)))
        self.assertCountEqual(outcomes,["success","denied"])

    def test_freshness_and_stop(self):
        self.enroll()
        result=self.sign_in(totp(SEED,self.now//30))
        csrf=result.json()["csrf_token"]
        headers={"Origin":ORIGIN,"X-CSRF-Token":csrf}
        self.now+=301
        endpoint="/api/v1/workers/metis_netswap/actions"
        req={"action":"start","expected":"a"*64}
        self.assertEqual(self.client.post(endpoint,json=req,headers=headers).status_code,428)
        self.assertNotEqual(self.client.post(endpoint,json={**req,"action":"stop"},headers=headers).status_code,428)
        self.assertEqual(self.client.post("/api/v1/auth/reauth",json={"password":PASSWORD,"otp":totp(SEED,self.now//30)},headers={"Origin":ORIGIN}).status_code,403)
        self.assertEqual(self.client.post("/api/v1/auth/reauth",json={"password":PASSWORD,"otp":totp(SEED,self.now//30)},headers=headers).status_code,200)
        self.assertNotEqual(self.client.post(endpoint,json=req,headers=headers).status_code,428)

    def test_session_list_and_revoke(self):
        self.enroll()
        first=self.store.login("admin",PASSWORD,otp=totp(SEED,self.now//30))[1]
        self.now+=30
        result=self.sign_in(totp(SEED,self.now//30))
        headers={"Origin":ORIGIN,"X-CSRF-Token":result.json()["csrf_token"]}
        listing=self.client.get("/api/v1/auth/sessions").json()["sessions"]
        self.assertEqual(len(listing),2)
        self.assertNotIn(first,str(listing))
        other=next(item for item in listing if not item["current"])
        self.assertEqual(self.client.post("/api/v1/auth/sessions/"+other["id"]+"/revoke",headers=headers).status_code,200)
        self.assertIsNone(self.store.session(first))
        self.assertEqual(self.client.get("/api/v1/auth/session").status_code,200)
