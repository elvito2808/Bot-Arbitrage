import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient
from control_protocol import UNITS
from web.backend.app import create_app
from web.backend.auth import provision
from web.backend.control import UnixControl, unavailable, validate_status
from web.backend.settings import Settings

ORIGIN = "https://bot.example.test"
PASSWORD = "fixture-only-long-password"
PEER = "cronos_mmfinance_v2"
REVISION = "a"*64
ROOT=Path(__file__).resolve().parents[2]


def status(worker):
    return dict(unavailable(worker), state="inactive",mode="Dry-Run" if worker=="metis_netswap" else "Read-only",
                observed_at=100,reason="available",reboot_intent=False,actions=["start"],revision=REVISION)


class ControlTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.state=Path(temp.name)
        provision(self.state,PASSWORD)
        self.manager=Mock()
        self.manager.statuses.return_value=(True,[status(w) for w in UNITS])
        self.manager.operate.return_value={"result":"success", "worker":dict(status(PEER),state="active")}
        self.client=TestClient(create_app(Settings(ORIGIN,self.state,ROOT/"web/frontend/dist"),
                                         control=self.manager),base_url=ORIGIN)
        self.addCleanup(self.client.close)

    def signin(self):
        return self.client.post("/api/v1/auth/login",json={"username":"admin","password":PASSWORD},
                                headers={"Origin":ORIGIN}).json()["csrf_token"]

    def action(self,csrf=None,body=None,worker=PEER,origin=ORIGIN):
        headers={"Origin":origin}
        if csrf: headers["X-CSRF-Token"]=csrf
        return self.client.post(f"/api/v1/workers/{worker}/actions",headers=headers,
            json=body or {"action":"start","expected":REVISION})

    def test_operation_requires_session_origin_and_csrf(self):
        self.assertEqual(self.action().status_code,401)
        csrf=self.signin()
        self.assertEqual(self.action().status_code,403)
        self.assertEqual(self.action(csrf,origin="https://evil.test").status_code,403)
        self.manager.operate.assert_not_called()
        self.assertEqual(self.action(csrf).status_code,200)
        self.manager.operate.assert_called_once_with(PEER,"start",REVISION)
        audit=self.client.get("/api/v1/audit").json()["events"]
        events=[(e["event"],e["result"]) for e in audit]
        self.assertIn((f"worker.{PEER}.start","requested"),events)
        self.assertIn((f"worker.{PEER}.start","success"),events)
        self.assertNotIn(csrf,str(audit))

    def test_normal_lifecycle_uses_same_authenticated_session(self):
        csrf=self.signin()
        for worker in ("metis_netswap","polygon_quickswap_v2"):
            self.manager.operate.return_value={"result":"success","worker":dict(status(worker),mode="Normal",state="active")}
            for action in ("start","restart"):
                self.assertEqual(self.action(csrf,body={"action":action,"expected":REVISION},worker=worker).status_code,200)
                self.manager.operate.assert_called_with(worker,action,REVISION)

    def test_invalid_operation_and_unit_are_denied_before_broker(self):
        csrf=self.signin()
        self.assertEqual(self.action(csrf,worker="sshd.service").status_code,404)
        for body in ({"action":"exec","expected":REVISION},{"action":"start","expected":"x"},
                     {"action":"start","expected":REVISION,"unit":"ssh.service"}):
            self.assertEqual(self.action(csrf,body=body).status_code,422)
        self.manager.operate.assert_not_called()

    def test_genuine_status_and_unknown_counts(self):
        self.signin()
        overview=self.client.get("/api/v1/overview").json()
        self.assertTrue(overview["control_connected"])
        self.assertEqual(overview["running_count"],0)
        self.assertEqual(overview["observed_at"],100)
        self.assertIsNone(overview["trades"])
        rows=[status(w) for w in UNITS]
        rows[0]=unavailable(rows[0]["id"])
        self.manager.statuses.return_value=(True,rows)
        overview=self.client.get("/api/v1/overview").json()
        self.assertIsNone(overview["running_count"])
        self.assertIsNone(overview["observed_at"])

    def test_ambiguous_result_no_retry(self):
        csrf=self.signin()
        self.manager.operate.return_value={"result":"unverified","worker":unavailable(PEER)}
        self.assertEqual(self.action(csrf).status_code,503)
        self.manager.operate.assert_called_once()

    def test_audit_failure_prevents_control(self):
        csrf=self.signin()
        with patch("web.backend.auth.AuthStore.record_operation",side_effect=OSError):
            self.assertEqual(self.action(csrf).status_code,503)
        self.manager.operate.assert_not_called()


class ClientTests(unittest.TestCase):
    def test_disconnected_unknown_and_mutation_unverified(self):
        client=UnixControl()
        with patch.object(client,"_exchange",side_effect=ConnectionRefusedError) as exchange:
            connected,rows=client.statuses()
            self.assertFalse(connected)
            self.assertTrue(all(w["state"]=="unknown" for w in rows))
            self.assertEqual(client.operate(PEER,"start",REVISION)["result"],"unverified")
            self.assertEqual(exchange.call_count,2)

    def test_quickswap_managed_controls_both_modes(self):
        worker="polygon_quickswap_v2"
        row=status(worker)|{"mode":"Dry-Run","reason":"shared_service"}
        self.assertEqual(validate_status(row,worker),row)
        self.assertEqual(validate_status(row|{"mode":"Normal"},worker)["mode"],"Normal")
        with self.assertRaises(ValueError):validate_status(row|{"mode":"Invalid"},worker)
        with self.assertRaises(ValueError):validate_status(row|{"actions":["enable_boot"]},worker)
        self.assertEqual(validate_status(row|{"mode":"Normal","actions":["select_dry_run"]},worker)["actions"],["select_dry_run"])

    def test_reject_bad_response_allow_normal_start(self):
        row=status("metis_netswap") | {"mode":"Normal"}
        self.assertEqual(validate_status(row,"metis_netswap"),row)
        with self.assertRaises(ValueError):
            validate_status(row|{"mode":"Invalid"},"metis_netswap")
        client=UnixControl()
        with patch.object(client,"_exchange",return_value={"workers":[status(PEER)]}):
            self.assertFalse(client.statuses()[0])
