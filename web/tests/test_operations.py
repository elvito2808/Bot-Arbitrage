import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock,patch
from fastapi.testclient import TestClient
from notification_schema import DEFAULT,revision
from web.backend.app import create_app
from web.backend.auth import provision
from web.backend.settings import Settings
from system_monitor import snapshot
ORIGIN="https://elvito.site"
class OperationsAPI(unittest.TestCase):
    def setUp(self):
        d=TemporaryDirectory();self.addCleanup(d.cleanup);root=Path(d.name);provision(root,"local-operations-fixture-password")
        self.control=Mock();self.client=TestClient(create_app(Settings(ORIGIN,root,Path.cwd()/"web/frontend/dist"),control=self.control),base_url=ORIGIN)
        self.addCleanup(self.client.close)
    def login(self):
        r=self.client.post("/api/v1/auth/login",json={"username":"admin","password":"local-operations-fixture-password"},headers={"Origin":ORIGIN})
        return {"Origin":ORIGIN,"X-CSRF-Token":r.json()["csrf_token"]}
    def test_auth_csrf_schema_audit_and_no_destination(self):
        self.assertEqual(self.client.get("/api/v1/notifications").status_code,401)
        self.assertEqual(self.client.get("/api/v1/system").status_code,401)
        h=self.login();url="/api/v1/notifications/test";payload={"expected":revision(DEFAULT)}
        self.assertEqual(self.client.post(url,json=payload,headers={"Origin":ORIGIN}).status_code,403)
        self.assertEqual(self.client.post(url,json=payload|{"recipient":"test"},headers=h).status_code,422)
        self.control.operations.assert_not_called()
        self.control.operations.return_value={"result":"success","id":"a"*32}
        self.assertEqual(self.client.post(url,json=payload,headers=h).status_code,200)
        self.control.operations.assert_called_once_with(dict(action="notifications_test",**payload))
        events=self.client.get("/api/v1/audit").json()["events"]
        self.assertIn(("notification.notifications_test","requested"),[(e["event"],e["result"]) for e in events])
        self.assertIn(("notification.notifications_test","success"),[(e["event"],e["result"]) for e in events])
    def test_policy_and_audit_failure(self):
        h=self.login();url="/api/v1/notifications/save";payload={"expected":revision(DEFAULT),"policy":DEFAULT}
        self.assertEqual(self.client.post(url,json=payload|{"policy":DEFAULT|{"token":"secret"}},headers=h).status_code,422)
        with patch("web.backend.auth.AuthStore.record_notification",side_effect=OSError):
            self.assertEqual(self.client.post(url,json=payload,headers=h).status_code,503)
        self.control.operations.assert_not_called()
        self.control.operations.return_value={"result":"success"}
        self.assertEqual(self.client.post(url,json=payload,headers=h).status_code,200)
    def test_monitor_validation_and_no_secret(self):
        self.login()
        def bad(*_):raise OSError()
        with patch("system_monitor.journal",return_value=None),patch("system_monitor.disk",return_value=None):
            self.control.operations.return_value=snapshot(runner=bad,read=bad)
        self.assertEqual(self.client.get("/api/v1/system").status_code,200)
        self.control.operations.return_value["services"][0]["raw"]="secret"
        r=self.client.get("/api/v1/system");self.assertEqual(r.status_code,503);self.assertNotIn("secret",r.text)
        self.control.operations.return_value={"result":"success","token":"secret"}
        r=self.client.get("/api/v1/notifications");self.assertEqual(r.status_code,503);self.assertNotIn("secret",r.text)
