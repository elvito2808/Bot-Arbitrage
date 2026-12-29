import concurrent.futures
import os
from unittest.mock import Mock, call, patch
from pathlib import Path
import tempfile
import unittest

from fastapi.testclient import TestClient
from configuration_schema import GENERAL_DEFAULT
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
        self.settings = Settings(ORIGIN,self.state,Path(__file__).resolve().parents[1]/"frontend/dist",require_mfa=True)
        self.manager = Mock()
        self.manager.operate.return_value = {"result":"success"}
        self.manager.configuration.return_value = {"result":"success"}
        self.client = TestClient(create_app(self.settings,clock=lambda:self.now,control=self.manager),base_url=ORIGIN)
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

    def test_mfa_session_allows_protected_operations_without_reverification(self):
        self.enroll()
        result=self.sign_in(totp(SEED,self.now//30))
        self.assertEqual(result.status_code,200)
        session=result.json()
        self.assertTrue(session["mfa_enabled"])
        self.assertNotIn("fresh_until",session)
        headers={"Origin":ORIGIN,"X-CSRF-Token":session["csrf_token"]}
        endpoint="/api/v1/workers/metis_netswap/actions"
        req={"action":"start","expected":"a"*64}
        # Operations at the old 5-minute boundary, and well beyond it, reach
        # the synthetic broker using only the original MFA-authenticated session.
        self.now+=300
        self.assertEqual(self.client.post(endpoint,json=req,headers=headers).status_code,200)
        self.now+=601
        self.assertEqual(self.client.post(endpoint,json={**req,"action":"restart"},headers=headers).status_code,200)
        self.assertEqual(self.client.post(endpoint,json={**req,"action":"stop"},headers=headers).status_code,200)
        self.manager.operate.assert_has_calls([
            call("metis_netswap","start","a"*64),
            call("metis_netswap","restart","a"*64),
            call("metis_netswap","stop","a"*64)])
        self.assertEqual(self.manager.operate.call_count,3)
        self.assertEqual(self.client.post("/api/v1/configuration/general/save",json={
            "expected":"a"*64,"values":GENERAL_DEFAULT},headers=headers).status_code,200)
        self.manager.configuration.assert_called_once_with({
            "action":"config_save","scope":"general","expected":"a"*64,"values":GENERAL_DEFAULT})
        self.assertFalse(any(row["event"]=="auth.reauth" for row in self.store.audit()))

    def test_session_survives_restart_but_csrf_origin_and_mfa_proof_still_required(self):
        self.enroll()
        result=self.sign_in(totp(SEED,self.now//30))
        headers={"Origin":ORIGIN,"X-CSRF-Token":result.json()["csrf_token"]}
        token=self.client.cookies.get(self.settings.cookie)
        self.now+=900
        # Persisted pre-update sessions use the existing session_security row.
        with TestClient(create_app(self.settings,clock=lambda:self.now,control=self.manager),base_url=ORIGIN) as reopened:
            reopened.cookies.set(self.settings.cookie,token,domain=self.settings.host,path="/")
            endpoint="/api/v1/workers/metis_netswap/actions"
            req={"action":"start","expected":"a"*64}
            self.assertEqual(reopened.post(endpoint,json=req,headers={"Origin":ORIGIN}).status_code,403)
            self.assertEqual(reopened.post(endpoint,json=req,headers={**headers,"X-CSRF-Token":"wrong"}).status_code,403)
            self.assertEqual(reopened.post(endpoint,json=req,headers={**headers,"Origin":"https://evil.test"}).status_code,403)
            self.manager.operate.assert_not_called()
            self.assertEqual(reopened.post(endpoint,json=req,headers=headers).status_code,200)
            self.manager.operate.assert_called_once_with("metis_netswap","start","a"*64)
            with self.store.connect() as db:
                db.execute("DELETE FROM session_security") # fixture database only
            self.assertEqual(reopened.post(endpoint,json=req,headers=headers).status_code,401)
            self.assertEqual(self.manager.operate.call_count,1)

    def test_mfa_session_idle_absolute_and_logout_still_end_privileges(self):
        self.enroll()
        result=self.sign_in(totp(SEED,self.now//30))
        headers={"Origin":ORIGIN,"X-CSRF-Token":result.json()["csrf_token"]}
        endpoint="/api/v1/workers/metis_netswap/actions"
        req={"action":"start","expected":"a"*64}
        self.now+=self.settings.idle_seconds
        self.assertEqual(self.client.post(endpoint,json=req,headers=headers).status_code,401)
        self.manager.operate.assert_not_called()
        result=self.sign_in(totp(SEED,self.now//30))
        headers={"Origin":ORIGIN,"X-CSRF-Token":result.json()["csrf_token"]}
        # Keep the session active until the unchanged eight-hour absolute expiry.
        deadline=result.json()["absolute_expires_at"]
        while self.now+1200<deadline:
            self.now+=1200
            self.assertEqual(self.client.get("/api/v1/auth/session").status_code,200)
        self.now=deadline-1
        self.assertEqual(self.client.post(endpoint,json=req,headers=headers).status_code,200)
        self.now=deadline
        self.assertEqual(self.client.post(endpoint,json=req,headers=headers).status_code,401)
        self.assertEqual(self.manager.operate.call_count,1)
        result=self.sign_in(totp(SEED,self.now//30))
        headers={"Origin":ORIGIN,"X-CSRF-Token":result.json()["csrf_token"]}
        token=self.client.cookies.get(self.settings.cookie)
        self.assertEqual(self.client.post("/api/v1/auth/logout",headers=headers).status_code,200)
        self.client.cookies.set(self.settings.cookie,token,domain=self.settings.host,path="/")
        self.assertEqual(self.client.post(endpoint,json=req,headers=headers).status_code,401)
        self.assertEqual(self.manager.operate.call_count,1)

    def test_legacy_reauth_endpoint_is_optional_and_still_protected(self):
        self.enroll()
        result=self.sign_in(totp(SEED,self.now//30))
        headers={"Origin":ORIGIN,"X-CSRF-Token":result.json()["csrf_token"]}
        self.now+=301
        creds={"password":PASSWORD,"otp":totp(SEED,self.now//30)}
        self.assertEqual(self.client.post("/api/v1/auth/reauth",json=creds,headers={"Origin":ORIGIN}).status_code,403)
        response=self.client.post("/api/v1/auth/reauth",json=creds,headers=headers)
        self.assertEqual(response.status_code,200)
        self.assertNotIn("fresh_until",response.json())
        self.assertEqual(response.json()["absolute_expires_at"],result.json()["absolute_expires_at"])
        self.assertEqual(self.client.post("/api/v1/auth/reauth",json=creds,headers=headers).status_code,401)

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
