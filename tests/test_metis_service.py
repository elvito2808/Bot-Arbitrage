from dataclasses import replace
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import Mock, patch

import main_bot
import metis_cli
import metis_service
from dex.netswap import NetSwap
from dex.saucerswap.rpc import RpcError
from kucoin.client import KuCoin
from kucoin.transport import Unavailable
from paper_trading import PaperLedger, paper_summary
from test_final_integration import MarketRelay
from test_kucoin import Rest
from test_netswap import WALLET


class Account(Rest):
    credentials = Mock(key="synthetic-key")

    def request(self, route, symbol=None):
        if route == "fees":
            return [{"symbol": symbol, "takerFeeRate": "0.001"}]
        return super().request(route, symbol)


class MissionTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.now = 100
        self.clock = lambda: self.now
        self.relay = MarketRelay()
        self.dex = NetSwap(self.relay, None, clock=self.clock)
        self.rest = Account(self.clock)
        self.market = KuCoin(rest=self.rest, clock=self.clock, wall=self.clock)
        self.balances = {"NetSwap": {"METIS": "500", "m.USDT": "5000"},
                         "KuCoin": {"METIS": "500", "USDT": "5000"}}
        self.path = self.root / "paper.sqlite3"
        self.policy = self.root / "account-fees.json"
        self.policy.write_text(json.dumps(dict(symbol="METIS-USDT", fee_currency="quote", tax_free=True,
            ceiling_rounding=True, discount_disabled=True, expires_unix=2000000000,
            api_key_sha256=sha256(b"synthetic-key").hexdigest())))
        self.ledger = PaperLedger(self.path, self.balances, new_session=True)
        self.worker = metis_service.MissionWorker(self.dex, WALLET, self.market, self.ledger,
                                                  Mock(), Mock(), self.policy)
        self.stop = Event()
        self.config = self.root / "service.json"
        self.config.write_text('{"mode":"Dry-Run"}')

    def test_paid_dry_fill_reset_and_duplicate(self):
        self.worker.refresh()
        self.worker.assess(self.stop)
        summary = paper_summary(self.path)
        self.assertNotEqual(summary["balances"], self.balances)
        stats, = summary["daily_utc"].values()
        self.assertEqual(stats["trades"], 1)
        self.assertGreater(stats["pnl_usdt"], Decimal("0.15"))
        self.worker.assess(self.stop)
        self.assertEqual(paper_summary(self.path), summary)
        PaperLedger(self.path, self.balances, new_session=True)
        self.assertEqual(paper_summary(self.path)["balances"], self.balances)
        self.assertEqual(paper_summary(self.path)["daily_utc"], summary["daily_utc"])
        self.assertTrue(all(symbol in (None, "METIS-USDT") for _, symbol in self.rest.calls))

    def test_startup_disconnect_reconnect_and_external_change(self):
        with self.assertRaises(Unavailable):
            self.worker.assess(self.stop)
        self.worker.refresh()
        self.relay.native -= 1
        self.worker.refresh()
        self.worker.logger.warning.assert_called()
        with patch.object(self.market, "balances", side_effect=Unavailable("disconnected")):
            with self.assertRaises(Unavailable):
                self.worker.refresh()
        with self.assertRaises(Unavailable):
            self.worker.assess(self.stop)
        self.worker.refresh()
        self.assertIsNotNone(self.worker.frame)

    def test_unknown_cost_or_unmatched_account_and_stop_prevent_fill(self):
        self.worker.refresh()
        with patch.object(self.dex, "estimate_network_fee", side_effect=RpcError("unknown")):
            self.worker.assess(self.stop)
        with patch.object(self.rest, "credentials", Mock(key="different")):
            self.worker.assess(self.stop)
        self.stop.set()
        self.worker.assess(self.stop)
        self.assertFalse(paper_summary(self.path)["daily_utc"])

    def test_snapshot_reuse_expiry_and_exact_volume(self):
        self.dex.settings = replace(self.dex.settings, quote_validity=10)
        self.market.settings = replace(self.market.settings, freshness=10)
        first = self.worker.quotes()["m.USDT"]
        self.now += 9
        self.assertIs(self.worker.quotes()["m.USDT"], first)
        self.now += 1
        self.assertIsNot(self.worker.quotes()["m.USDT"], first)
        self.assertEqual(self.worker.quotes()["m.USDT"].dex.amount, 50 * 10**18)

    def test_owner_defaults_atomic_edit_and_boot_gate(self):
        settings, retry = metis_service.config(self.config)
        self.assertEqual((settings.interval, retry, settings.balance_interval, settings.quote_validity,
                          settings.max_loss, settings.second_leg_retries), (5, 5, 30, 10, Decimal(".15"), 3))
        metis_cli.edit(self.config, "amount", "40")
        self.assertEqual(metis_service.config(self.config)[0].amount, 40)
        with self.assertRaises(ValueError):
            metis_cli.edit(self.config, "amount", "-5")
        self.assertEqual(metis_service.config(self.config)[0].amount, 40)
        self.config.write_text('{"mode":"Normal"}')
        with patch("metis_service._market") as market, self.assertRaisesRegex(ValueError, "hold"):
            metis_service.serve(self.config, self.root, self.stop)
        market.assert_not_called()

    def test_operator_exit_and_hbar_disabled(self):
        with patch("builtins.input", side_effect=["6", "5", "4", "0", "0"]), patch(
                "metis_cli.subprocess.run") as control:
            metis_cli.menu()
        control.assert_called_once_with(["systemctl", "--no-pager", "status", metis_cli.UNIT], check=True)
        with patch("sys.argv", ["main_bot", "--integrated-hbar"]), patch("main_bot._market") as market:
            with self.assertRaises(SystemExit):
                main_bot.main()
            market.assert_not_called()

    def test_timer_and_cycle_run_with_only_read_providers(self):
        self.config.write_text('{"mode":"Dry-Run","amount":"50","interval":1,"retry_interval":1,"balance_interval":1}')
        balances = {"SaucerSwap": {"HBAR": "0", "USDC": "0"}, **self.balances}
        balances["KuCoin"]["HBAR"] = "0"
        self.config.with_name("balances.json").write_text(json.dumps(balances))
        first = self.market.balances
        attempts = 0

        def observe(**kwargs):
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise Unavailable("temporary exchange failure")
            return first(**kwargs)

        def finish(*args, **kwargs):
            self.stop.set()
            return "blocked"

        from threading import Timer
        watchdog = Timer(7, self.stop.set)
        watchdog.start()
        self.addCleanup(watchdog.cancel)
        with patch("metis_service._metis_worker", return_value=self.worker), patch(
                "metis_service._market", return_value=self.market), patch.object(
                self.market, "balances", side_effect=observe), patch.object(
                PaperLedger, "trade", side_effect=finish) as submit, patch(
                "metis_service.worker_logging", return_value=(Mock(), Mock())):
            metis_service.serve(self.config, self.root, self.stop)
        submit.assert_called_once()
        self.assertGreaterEqual(attempts, 2)

    def test_mode_change_and_double_start_require_stopped_owner(self):
        from metis_service import service_ownership
        with service_ownership(self.root), self.assertRaises(BlockingIOError):
            with service_ownership(self.root):
                self.fail("duplicate owner")
        with patch("metis_cli.CONFIG", self.config), patch("builtins.input", return_value="2"), patch(
                "metis_cli.subprocess.run", return_value=Mock(stdout="active")), self.assertRaisesRegex(
                ValueError, "stop the service"):
            metis_cli.select_mode()
        with patch("metis_cli.CONFIG", self.config), patch("metis_cli.STATE", self.root), patch(
                "builtins.input", return_value="2"), patch("metis_cli.subprocess.run",
                return_value=Mock(stdout="inactive")), self.assertRaises(FileNotFoundError):
            metis_cli.select_mode()
        self.assertEqual(json.loads(self.config.read_text())["mode"], "Dry-Run")

    def test_unit_boot_stop_and_privileges(self):
        import configparser
        unit = configparser.ConfigParser()
        unit.read(Path(__file__).resolve().parents[1] / "deploy/metis-bot.service")
        self.assertEqual(unit["Install"]["WantedBy"], "multi-user.target")
        self.assertEqual(unit["Service"]["User"], "metis-bot")
        self.assertEqual(unit["Service"]["Restart"], "on-failure")
        self.assertIn("-m metis_service", unit["Service"]["ExecStart"])
        self.assertEqual(unit["Service"]["ProtectSystem"], "strict")
