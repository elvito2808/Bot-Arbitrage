import unittest
from unittest.mock import Mock, patch
from tempfile import TemporaryDirectory
from pathlib import Path
from fastapi.testclient import TestClient
from control_protocol import UNITS
from web.backend.app import create_app
from web.backend.auth import provision
from web.backend.settings import Settings
from web.backend.control import UnixControl
from web.backend.telemetry import validate

ORIGIN="https://elvito.site"
W=list(UNITS)[1]
REV="a"*64
PASSWORD="local-only-fixture-password"

def log_response():
    return dict(result="success",worker=W,available=True,page=0,more=False,
                events=[dict(id="b"*32,at=1800000000,code="quote",block=123)])

class DetailedEvents(unittest.TestCase):
    def test_only_bounded_stage_details_cross_api(self):
        data=log_response()
        data["events"][0].update(stage="dex_quote",cycle=4,detail="timeout",duration_ms=123)
        result=validate(dict(action="live_logs",worker=W,page=0),data)
        self.assertEqual(result["events"][0]["cycle"],4)
        data["events"][0]["detail"]="https://private.invalid/secret"
        with self.assertRaises(ValueError):validate(dict(action="live_logs",worker=W,page=0),data)

class TelemetryAPI(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory();self.addCleanup(temp.cleanup)
        state=Path(temp.name);provision(state,PASSWORD)
        self.manager=Mock()
        self.manager.telemetry.return_value={"result":"success"}
        self.client=TestClient(create_app(Settings(ORIGIN,state,Path.cwd()/"web/frontend/dist"),
             control=self.manager),base_url=ORIGIN)
        self.addCleanup(self.client.close)

    def signin(self):
        return self.client.post("/api/v1/auth/login",json={"username":"admin","password":PASSWORD},
            headers={"Origin":ORIGIN}).json()["csrf_token"]

    def test_reads_authentication_scope_and_page(self):
        self.assertEqual(self.client.get("/api/v1/live/"+W).status_code,401)
        self.assertEqual(self.client.get("/api/v1/logs/"+W).status_code,401)
        self.signin()
        self.assertEqual(self.client.get("/api/v1/live/sshd.service").status_code,404)
        self.assertEqual(self.client.get("/api/v1/logs/"+W+"?page=4").status_code,422)
        self.manager.telemetry.assert_not_called()
        self.client.get("/api/v1/live/"+W)
        self.manager.telemetry.assert_called_once_with(dict(action="live_get",worker=W))

    def test_mutation_csrf_origin_and_strict_payload(self):
        csrf=self.signin();url="/api/v1/connections/"+W
        h={"Origin":ORIGIN,"X-CSRF-Token":csrf}
        self.assertEqual(self.client.post(url+"/probe",headers={"Origin":ORIGIN},json={}).status_code,403)
        self.assertEqual(self.client.post(url+"/probe",headers=h|{"Origin":"https://evil.invalid"},json={}).status_code,403)
        self.assertEqual(self.client.post(url+"/probe",headers=h,json={"url":"https://evil.invalid"}).status_code,422)
        self.assertEqual(self.client.post(url+"/select",headers=h,json={"slot":"backup","expected":REV,"selection_revision":REV,"url":"secret"}).status_code,422)
        self.manager.telemetry.assert_not_called()
        self.assertEqual(self.client.post(url+"/probe",headers=h,json={}).status_code,200)
        self.manager.telemetry.assert_called_once_with(dict(action="connection_probe",worker=W))
        events=self.client.get("/api/v1/audit").json()["events"]
        self.assertIn(("connection."+W+".connection_probe","requested"),[(e["event"],e["result"]) for e in events])
        self.assertNotIn(csrf,str(events))

    def test_audit_failure_and_disconnection(self):
        token=self.signin();h={"Origin":ORIGIN,"X-CSRF-Token":token}
        with patch("web.backend.auth.AuthStore.record_connection",side_effect=OSError):
            self.assertEqual(self.client.post("/api/v1/connections/"+W+"/probe",headers=h,json={}).status_code,503)
        self.manager.telemetry.assert_not_called()
        self.manager.telemetry.side_effect=ConnectionRefusedError
        self.assertEqual(self.client.get("/api/v1/live/"+W).status_code,503)
        self.manager.telemetry.assert_called_once()

    def test_client_rejects_extra_secret_and_translates_event(self):
        msg=dict(action="live_logs",worker=W,page=0)
        data=log_response()
        self.assertEqual(validate(msg,data)["events"][0]["message"],"DEX quote observed")
        data["events"][0]["message"]="SECRET"
        with patch.object(UnixControl,"_exchange",return_value=data):
            self.assertEqual(UnixControl().telemetry(msg),{"result":"unavailable"})
