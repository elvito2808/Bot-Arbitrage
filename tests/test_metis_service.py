from dataclasses import replace
from decimal import Decimal
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import Mock, patch

import main_bot
import metis_cli
from dex.netswap import cli
import metis_service
from dex.netswap import NetSwap
from rpc import RpcError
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
        self.ledger = PaperLedger(self.path, self.balances, new_session=True)
        # Match the managed production UMask=0077 before history inspection.
        self.path.chmod(0o600)
        self.worker = metis_service.MissionWorker(self.dex, WALLET, self.market, self.ledger,
                                                  Mock(), Mock())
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
        self.worker.diagnose(self.dex, self.market)
        self.relay.native -= 1
        self.worker.diagnose(self.dex, self.market)
        self.worker.logger.warning.assert_called()
        with patch.object(self.market, "balances", side_effect=Unavailable("disconnected")):
            with self.assertRaises(Unavailable):
                self.worker.diagnose(self.dex, self.market)
            self.assertIsNone(self.worker.observed)
            self.worker.assess(self.stop)
        self.worker.diagnose(self.dex, self.market)
        self.assertIsNotNone(self.worker.observed)
        self.assertIsNotNone(self.worker.frame)

    def test_fixed_cost_without_matching_account_and_stop_prevents_new_fill(self):
        self.worker.refresh()
        with patch.object(self.dex, "estimate_network_fee", side_effect=RpcError("unknown")):
            self.worker.assess(self.stop)
        with patch.object(self.rest, "credentials", Mock(key="different")):
            self.worker.assess(self.stop)
        history = paper_summary(self.path)["daily_utc"]
        self.assertTrue(history)
        self.stop.set()
        self.worker.assess(self.stop)
        self.assertEqual(paper_summary(self.path)["daily_utc"], history)

    def test_snapshot_reuse_expiry_and_exact_volume(self):
        self.dex.settings = replace(self.dex.settings, quote_validity=10)
        self.market.settings = replace(self.market.settings, freshness=10)
        first = self.worker.quotes()["m.USDT"]
        self.now += 9
        self.assertIsNot(self.worker.quotes()["m.USDT"], first)
        self.now += 1
        self.assertIsNot(self.worker.quotes()["m.USDT"], first)
        self.assertEqual(self.worker.quotes()["m.USDT"].dex.amount, 50 * 10**18)

    def test_owner_defaults_atomic_edit_and_boot_gate(self):
        settings, retry = metis_service.config(self.config)
        self.assertEqual((settings.interval, retry, settings.balance_interval, settings.quote_validity,
                          settings.max_loss, settings.second_leg_retries), (5, 5, 1800, 10, Decimal(".15"), 0))
        cli.edit(self.config, "amount", "40")
        self.assertEqual(metis_service.config(self.config)[0].amount, 40)
        with self.assertRaises(ValueError):
            cli.edit(self.config, "amount", "-5")
        self.assertEqual(metis_service.config(self.config)[0].amount, 40)
        self.config.write_text('{"mode":"Normal"}')
        with patch("metis_service._market") as market, self.assertRaisesRegex(ValueError, "execution lock"):
            metis_service.serve(self.config, self.root, self.stop)
        market.assert_not_called()

    def test_operator_exit_and_removed_switch_rejected(self):
        with patch.object(metis_cli, "INSTALLED_MARKER", self.root / "installed"), \
                patch.multiple(cli, CONFIG=self.config, STATE=self.root), \
                patch("builtins.input", side_effect=["5", "4", "0", "0"]), patch(
                "dex.netswap.cli.subprocess.run") as control:
            metis_cli.menu()
        control.assert_any_call(["systemctl", "show", "-p", "ActiveState", "--value", cli.UNIT],
                                capture_output=True, text=True, check=True)
        with patch("sys.argv", ["main_bot", "--integrated-hbar"]), patch("main_bot._market") as market:
            with self.assertRaises(SystemExit):
                main_bot.main()
            market.assert_not_called()

    def test_timer_and_cycle_run_with_only_read_providers(self):
        self.config.write_text('{"mode":"Dry-Run","amount":"50","interval":1,"retry_interval":1,"balance_interval":1}')
        balances = {"ArchivedVenue": {"OLD": "0"}, **self.balances}
        balances["KuCoin"]["OLD"] = "0"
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
        self.assertGreaterEqual(attempts, 1)

    def test_stopped_mode_selection_and_exclusive_service_lock(self):
        from metis_service import service_ownership
        with service_ownership(self.root), self.assertRaises(BlockingIOError):
            with service_ownership(self.root):
                self.fail("duplicate owner")
        with patch("dex.netswap.cli.CONFIG", self.config), patch("dex.netswap.cli.STATE", self.root), patch(
                "builtins.input", return_value="2"), patch("dex.netswap.cli.service_state", return_value="inactive"):
            cli.select_mode()
        self.assertEqual(json.loads(self.config.read_text())["mode"], "Normal")

    def test_unit_boot_stop_and_privileges(self):
        import configparser
        unit = configparser.ConfigParser()
        unit.read(Path(__file__).resolve().parents[1] / "deploy/metis-bot.service")
        self.assertEqual(unit["Install"]["WantedBy"], "multi-user.target")
        self.assertEqual(unit["Service"]["User"], "metis-bot")
        self.assertEqual(unit["Service"]["Restart"], "on-failure")
        self.assertIn("-m metis_service", unit["Service"]["ExecStart"])
        self.assertEqual(unit["Service"]["ProtectSystem"], "strict")
        self.assertEqual(unit["Service"]["LoadCredential"], "account:/etc/metis-bot/credentials")
        rules = Path(__file__).resolve().parents[1] / "deploy/metis-bot.conf"
        self.assertIn("d /etc/metis-bot/credentials 0700 root root -", rules.read_text())
