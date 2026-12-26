"""Owner VPS regressions. All filesystem and clock fixtures are local."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier, Event
import unittest
from unittest.mock import Mock, patch

import execution_journal
from lock_fixture import isolated_lock
import metis_cli
from dex.netswap import cli
from metis_service import BalanceTimer, config, diagnostic
from rpc import RpcError
from kucoin.transport import Unavailable
import test_metis_service as service_tests
from paper_trading import paper_summary

ROOT = Path(__file__).resolve().parents[1]


class VPSRegression(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_lock_provisioning_boot_and_permissions(self):
        rules = (ROOT / "deploy/metis-bot.conf").read_text().splitlines()
        self.assertIn("d /run/bot-arbitrage 0750 root metis-bot -", rules)
        self.assertIn(f"f {execution_journal.EXECUTION_LOCK} 0640 root metis-bot -", rules)
        unit = (ROOT / "deploy/metis-bot.service").read_text()
        self.assertIn("systemd-tmpfiles-setup.service", unit)
        self.assertIn("ReadOnlyPaths=/run/bot-arbitrage", unit)
        self.assertNotIn("/tmp/", unit)
        with isolated_lock(self.root) as path:
            inode = path.stat().st_ino
            with execution_journal.execution_ownership() as held:
                path.touch()
                self.assertTrue(held())
                with self.assertRaises(BlockingIOError), execution_journal.execution_ownership():
                    self.fail("duplicate writer")
            self.assertEqual(inode, path.stat().st_ino)

    def test_lock_missing_insecure_and_symlink_fail_closed(self):
        with isolated_lock(self.root) as path:
            path.chmod(0o666)
            with self.assertRaises(RuntimeError), execution_journal.execution_ownership():
                self.fail()
            path.unlink()
            with self.assertRaises(FileNotFoundError), execution_journal.execution_ownership():
                self.fail()
            path.symlink_to(self.root / "other")
            with self.assertRaises(OSError), execution_journal.execution_ownership():
                self.fail()

    def test_both_modes_and_routes_use_owner_timing(self):
        for mode in ("Normal", "Dry-Run"):
            path = self.root / "service.json"
            path.write_text(json.dumps({"mode": mode, "usdc": {}}))
            settings, retry = config(path)
            for route in (settings, settings.usdc):
                self.assertEqual((route.interval, retry, route.quote_validity, route.balance_interval),
                                 (5, 5, 10, 1800))
        self.assertEqual(config(ROOT / "examples/metis-service.json")[0].balance_interval, 1800)

    def test_slow_refresh_start_to_start_failure_and_recovery(self):
        now, starts, delays = [0], [], []
        stop, log = Event(), Mock()
        timer = BalanceTimer(lambda: now[0])

        def read():
            self.assertFalse(timer.ready())
            starts.append(now[0])
            now[0] += 12
            if len(starts) == 2:
                raise Unavailable("secret")

        def wait(delay):
            delays.append(delay)
            self.assertEqual(timer.ready(), len(starts) != 2)
            now[0] += delay
            self.assertFalse(timer.ready())
            if len(starts) == 3:
                stop.set()

        with patch.object(timer.wake, "wait", side_effect=wait):
            timer.run(stop, read, 1800, 5, log, "balance")
        self.assertEqual(starts, [0, 1800, 1817])
        self.assertEqual(delays, [1788, 5, 1788])
        self.assertNotIn("secret", str(log.mock_calls))

    def test_overdue_result_is_never_admitted(self):
        stop, now, log = Event(), [0], Mock()
        timer = BalanceTimer(lambda: now[0])
        def slow():
            now[0] += 1801
        def wait(delay):
            self.assertEqual(delay, 5)
            self.assertFalse(timer.ready())
            stop.set()
        with patch.object(timer.wake, "wait", side_effect=wait):
            timer.run(stop, slow, 1800, 5, log, "Normal")
        self.assertIn("expired balance frame", str(log.mock_calls))

    def test_ledger_failure_invalidates_frame_and_recovers(self):
        case = service_tests.MissionTest()
        case.setUp()
        self.addCleanup(case.doCleanups)
        worker = case.worker
        worker.refresh()
        case.now = worker.frame[2]
        with patch.object(worker.ledger, "inventory", side_effect=OSError), self.assertRaises(OSError):
            worker.assess(case.stop)
        self.assertIsNone(worker.frame)
        worker.refresh()
        worker.assess(case.stop)
        self.assertTrue(paper_summary(case.path)["daily_utc"])

    def test_post_trade_wakeup_during_refresh_discards_old_result(self):
        timer, stop = BalanceTimer(lambda: 42), Event()
        calls = []
        def read():
            calls.append(1)
            if len(calls) == 1:
                timer.request()
            else:
                self.assertFalse(timer.ready())
                stop.set()
        timer.run(stop, read, 1800, 5, Mock(), "balances")
        self.assertEqual(len(calls), 2)

    def test_concurrent_cycles_at_expiry_while_diagnostic_stalls(self):
        case = service_tests.MissionTest()
        case.setUp()
        self.addCleanup(case.doCleanups)
        worker = case.worker
        worker.refresh()
        case.now = worker.frame[2]
        started, release, gate = Event(), Event(), Barrier(2)
        def stalled(**kwargs):
            started.set()
            release.wait(5)
            raise Unavailable("private read")
        def cycle():
            gate.wait(2)
            worker.assess(case.stop)
        with ThreadPoolExecutor(3) as pool, patch.object(case.market, "balances", side_effect=stalled):
            observation = pool.submit(worker.diagnose, case.dex, case.market)
            try:
                self.assertTrue(started.wait(2))
                cycles = [pool.submit(cycle) for _ in range(2)]
                for job in cycles:
                    job.result(2)
            finally:
                release.set()
            with self.assertRaises(Unavailable):
                observation.result()
        self.assertGreater(worker.frame[2], case.now)
        daily, = paper_summary(case.path)["daily_utc"].values()
        self.assertEqual(daily["trades"], 1)
        self.assertTrue(worker.timer.wake.is_set())

    def test_sanitized_errors(self):
        for err, label in ((RpcError("timeout key=secret"), "Metis RPC"),
                           (Unavailable("secret"), "KuCoin API"),
                           (json.JSONDecodeError("secret", "secret", 0), "line 1")):
            detail = diagnostic("configuration", err)
            self.assertIn(label, detail)
            self.assertNotIn("secret", detail)

    def test_view_and_back_and_empty_trades(self):
        path = self.root / "service.json"
        path.write_text('{"mode":"Dry-Run"}')
        log = self.root / "logs/METIS/trades.log"
        log.parent.mkdir(parents=True)
        for back in ("", "0"):
            output = StringIO()
            with patch.object(metis_cli, "INSTALLED_MARKER", self.root / "installed"), \
                    patch.object(cli, "CONFIG", path), patch.object(cli, "STATE", self.root), patch(
                    "builtins.input", side_effect=["5", "5", back, "8", "0", "0"]), patch(
                    "dex.netswap.cli.subprocess.run") as tail, patch("dex.netswap.cli.edit") as edit, redirect_stdout(output):
                metis_cli.menu()
            self.assertIn("Dry-Run", output.getvalue())
            self.assertIn("No trades recorded", output.getvalue())
            self.assertNotIn("failed", output.getvalue())
            edit.assert_not_called()
            self.assertTrue(all(call.args[0][:2] == ["systemctl", "show"] for call in tail.call_args_list))
            log.touch()
