from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock,patch
from fastapi.testclient import TestClient
from maintenance_schema import empty,revision
from web.backend.app import create_app
from web.backend.auth import provision
from web.backend.settings import Settings

ORIGIN="https://elvito.site"
class MaintenanceAPI(unittest.TestCase):
    def setUp(self):
        d=TemporaryDirectory();self.addCleanup(d.cleanup);root=Path(d.name);provision(root,"local-maintenance-fixture-password")
        self.control=Mock();self.client=TestClient(create_app(Settings(ORIGIN,root,Path.cwd()/"web/frontend/dist"),control=self.control),base_url=ORIGIN)
        self.addCleanup(self.client.close)
    def login(self):
        r=self.client.post("/api/v1/auth/login",json={"username":"admin","password":"local-maintenance-fixture-password"},headers={"Origin":ORIGIN})
        return {"Origin":ORIGIN,"X-CSRF-Token":r.json()["csrf_token"]}
    def test_auth_csrf_no_shell_and_queue_audit(self):
        self.assertEqual(self.client.get("/api/v1/maintenance").status_code,401)
        h=self.login();url="/api/v1/maintenance/request";m=dict(expected=revision(empty()),operation="backup",target=None)
        self.assertEqual(self.client.post(url,json=m,headers={"Origin":ORIGIN}).status_code,403)
        self.assertEqual(self.client.post(url,json=m|{"command":"sudo rm"},headers=h).status_code,422)
        self.assertEqual(self.client.post(url,json=m|{"operation":"activate","target":"../etc"},headers=h).status_code,422)
        self.control.maintenance.assert_not_called()
        self.control.maintenance.return_value={"result":"success","id":"a"*32}
        self.assertEqual(self.client.post(url,json=m,headers=h).status_code,200)
        self.control.maintenance.assert_called_once_with(dict(action="maintenance_request",**m))
        events=self.client.get("/api/v1/audit").json()["events"]
        self.assertIn(("maintenance.backup","requested"),[(e["event"],e["result"]) for e in events])
    def test_audit_failure_and_catalog_validation(self):
        h=self.login();url="/api/v1/maintenance/request"
        with patch("web.backend.auth.AuthStore.record_maintenance",side_effect=OSError):
            self.assertEqual(self.client.post(url,json=dict(expected=revision(empty()),operation="check"),headers=h).status_code,503)
        self.control.maintenance.assert_not_called()
        self.control.maintenance.return_value=dict(result="success",catalog=empty(),revision=revision(empty()))
        self.assertEqual(self.client.get("/api/v1/maintenance").status_code,200)
        self.control.maintenance.return_value["catalog"]["private_path"]="secret"
        r=self.client.get("/api/v1/maintenance");self.assertEqual(r.status_code,503);self.assertNotIn("secret",r.text)
        self.control.maintenance.return_value={"result":"success"}
        self.assertEqual(self.client.post("/api/v1/maintenance/cancel",json={"expected":revision(empty())},headers=h).status_code,200)
