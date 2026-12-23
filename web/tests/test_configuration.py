"""Authenticated config endpoints and defensive public response validation."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
from fastapi.testclient import TestClient

from configuration_schema import GENERAL, GENERAL_DEFAULT
from web.backend.app import create_app
from web.backend.auth import provision
from web.backend.settings import Settings
from web.backend.control import UnixControl
from web.backend.configuration import validate_response

ROOT=Path(__file__).resolve().parents[2]
ORIGIN="https://bot.example.test"
PASSWORD="fixture-password-only"
REV="a"*64


def response(values=None):
    values=GENERAL_DEFAULT.copy() if values is None else values
    return dict(result="success",version=None,config=dict(scope=GENERAL,values=values,effective=values.copy(),
                source="defaults",fixed={},revision=REV,version="b"*64,effective_version="b"*64,history=[],history_count=0,history_page=0,writable=True,reason="stopped"))


class ConfigurationTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory();self.addCleanup(temp.cleanup)
        path=Path(temp.name);provision(path,PASSWORD)
        manager=Mock()
        manager.configuration.side_effect=lambda message:validate_response(message["scope"],response())
        self.manager=manager
        self.client=TestClient(create_app(Settings(ORIGIN,path,ROOT/"web/frontend/dist"),control=manager),base_url=ORIGIN)
        self.addCleanup(self.client.close)

    def login(self):
        return self.client.post("/api/v1/auth/login",json={"username":"admin","password":PASSWORD},
                                headers={"Origin":ORIGIN}).json()["csrf_token"]

    def save(self,csrf=None,values=None,scope=GENERAL,origin=ORIGIN):
        headers={"Origin":origin}
        if csrf:headers["X-CSRF-Token"]=csrf
        return self.client.post("/api/v1/configuration/"+scope+"/save",headers=headers,
            json=dict(expected=REV,values=GENERAL_DEFAULT if values is None else values))

    def test_auth_csrf_origin_and_audit(self):
        self.assertEqual(self.client.get("/api/v1/configuration/general").status_code,401)
        self.assertEqual(self.save().status_code,401)
        token=self.login()
        self.assertEqual(self.client.get("/api/v1/configuration/general").status_code,200)
        self.manager.configuration.reset_mock()
        self.assertEqual(self.save().status_code,403)
        self.assertEqual(self.save(token,origin="https://evil.test").status_code,403)
        self.manager.configuration.assert_not_called()
        self.assertEqual(self.save(token).status_code,200)
        self.manager.configuration.assert_called_once_with(dict(action="config_save",scope=GENERAL,expected=REV,values=GENERAL_DEFAULT))
        events=self.client.get("/api/v1/audit").json()["events"]
        self.assertIn(("configuration.general.config_save","requested"),[(e["event"],e["result"]) for e in events])
        self.assertIn(("configuration.general.config_save","success"),[(e["event"],e["result"]) for e in events])

    def test_bad_values_and_unknown_scope(self):
        token=self.login()
        for values in (GENERAL_DEFAULT|{"interval":"5"},GENERAL_DEFAULT|{"interval":False},
                        GENERAL_DEFAULT|{"rpc_secret":"fixture-secret"},GENERAL_DEFAULT|{"budget":999}):
            r=self.save(token,values)
            self.assertEqual(r.status_code,422)
            self.assertNotIn("fixture-secret",r.text)
        self.assertEqual(self.save(token,scope="sshd.service").status_code,404)
        self.manager.configuration.assert_not_called()

    def test_backup_restore_and_version_exact(self):
        token=self.login();headers={"Origin":ORIGIN,"X-CSRF-Token":token}
        base="/api/v1/configuration/general"
        self.assertEqual(self.client.post(base+"/backup",headers=headers,json={"expected":REV}).status_code,200)
        self.assertEqual(self.client.post(base+"/restore",headers=headers,json={"expected":REV,"version":"b"*64}).status_code,200)
        self.assertEqual(self.client.get(base+"/versions/"+"b"*64).status_code,200)
        self.assertEqual(self.client.get(base+"/versions/bad").status_code,422)
        self.assertEqual(self.client.post(base+"/restore",headers=headers,json={"expected":REV,"version":"b"*64,"path":"x"}).status_code,422)
        self.assertEqual(self.manager.configuration.call_count,3)

    def test_audit_failure_and_ambiguous_no_retry(self):
        token=self.login()
        with patch("web.backend.auth.AuthStore.record_configuration",side_effect=OSError):
            self.assertEqual(self.save(token).status_code,503)
        self.manager.configuration.assert_not_called()
        self.manager.configuration.side_effect=ConnectionRefusedError
        self.assertEqual(self.save(token).status_code,503)
        self.manager.configuration.assert_called_once()

    def test_control_client_rejects_leaks_and_malformed(self):
        client=UnixControl()
        for payload in (response()|{"secret":"never"},response(GENERAL_DEFAULT|{"secret":"never"}),response(GENERAL_DEFAULT|{"interval":True})):
            with patch.object(client,"_exchange",return_value=payload):
                result=client.configuration({"action":"config_get","scope":GENERAL})
                self.assertEqual(result["result"],"unavailable")
                self.assertNotIn("never",str(result))
        with patch.object(client,"_exchange",side_effect=TimeoutError) as exchange:
            self.assertEqual(client.configuration({"action":"config_save","scope":GENERAL})["result"],"unverified")
            exchange.assert_called_once()
