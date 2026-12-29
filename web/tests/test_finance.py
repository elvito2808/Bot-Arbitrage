from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock
from fastapi.testclient import TestClient
from web.backend.app import create_app
from web.backend.auth import provision
from web.backend.settings import Settings

ORIGIN="https://elvito.site"
class FinanceAPI(unittest.TestCase):
    def setUp(self):
        d=TemporaryDirectory();self.addCleanup(d.cleanup)
        state=Path(d.name);provision(state,"local-finance-test-password")
        self.control=Mock();self.client=TestClient(create_app(Settings(ORIGIN,state,Path.cwd()/"web/frontend/dist"),control=self.control),base_url=ORIGIN)
        self.addCleanup(self.client.close)
    def signin(self):
        self.assertEqual(self.client.post("/api/v1/auth/login",json={"username":"admin","password":"local-finance-test-password"},headers={"Origin":ORIGIN}).status_code,200)
    def test_auth_and_no_mutation(self):
        url="/api/v1/finance/live"
        self.assertEqual(self.client.get(url).status_code,401)
        self.signin()
        self.control.finance.return_value=dict(result="success",mode="Normal",state="inactive",server_time=1800000000,observed=False,opportunities=[],balance=None)
        self.assertEqual(self.client.get(url).status_code,200)
        self.control.finance.assert_called_once_with({"action":"finance_live"})
        self.assertIn(self.client.post(url).status_code,(403,405))
        self.control.finance.assert_called_once()
    def test_reject_filters_and_mixed_mode(self):
        self.signin();url="/api/v1/finance/trades?mode=Normal"
        for q in ("&route=secret","&state=secret","&before=0","&since=bad","&since=2026-12-24&until=2026-12-23"):
            self.assertEqual(self.client.get(url+q).status_code,422)
        self.control.finance.assert_not_called()
        self.control.finance.return_value=dict(result="success",mode="Dry-Run",records=[],next=None,secret="hidden")
        r=self.client.get(url);self.assertEqual(r.status_code,503);self.assertNotIn("hidden",r.text)
        self.control.finance.return_value=dict(result="success",mode="Normal",records=[],next=None)
        self.assertEqual(self.client.get(url).status_code,200)
        self.control.finance.assert_called_with(dict(action="trade_history",mode="Normal",route="all",state="all",before=None,since=None,until=None))
    def test_latest_balance_and_completed_summary_api(self):
        url="/api/v1/finance/latest-balance?mode=Normal"
        self.assertEqual(self.client.get(url).status_code,401)
        self.signin()
        row=dict(id="a"*32,mode="Normal",at=1799999990,expires_at=1800000001,rows=[dict(venue="KuCoin",asset="USDT",available="100",held=None,protected=None,reserve_low=None)])
        self.control.finance.return_value=dict(result="success",mode="Normal",frame=row,sampled_at=1800000000)
        self.assertEqual(self.client.get(url).json()["frame"],row)
        self.control.finance.assert_called_with(dict(action="latest_balance",mode="Normal"))
        self.control.finance.return_value["frame"]["mode"]="Dry-Run"
        self.assertEqual(self.client.get(url).status_code,503)
        self.client.get("/api/v1/finance/summary?mode=Normal&completed=true")
        self.control.finance.assert_called_with(dict(action="completed_trade_summary",mode="Normal"))

    def test_quickswap_history_route_filter(self):
        self.signin()
        self.control.finance.return_value=dict(result="success",mode="Normal",records=[],next=None)
        r=self.client.get("/api/v1/finance/trades?mode=Normal&route=USDC.e")
        self.assertEqual(r.status_code,200)
        self.control.finance.assert_called_once_with(dict(action="trade_history",mode="Normal",route="USDC.e",state="all",before=None,since=None,until=None))

    def test_reject_stale_and_leaked_data(self):
        self.signin()
        self.control.finance.return_value=dict(result="success",mode="Normal",state="active",server_time=1800000000,observed=True,opportunities=[],balance=dict(id="a"*32,mode="Dry-Run",at=1799999990,expires_at=1800000001,rows=[dict(venue="NetSwap",asset="METIS",available="1",held=None,protected=None,reserve_low=None)]))
        self.assertEqual(self.client.get("/api/v1/finance/live").status_code,503)
        self.control.finance.return_value["balance"]["mode"]="Normal"
        self.assertEqual(self.client.get("/api/v1/finance/live").status_code,200)
        self.control.finance.return_value["balance"]["expires_at"]=1799999999
        self.assertEqual(self.client.get("/api/v1/finance/live").status_code,503)
