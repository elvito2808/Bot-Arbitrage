"""CLI-NORMAL-SIMPLIFY-001. Files and both venue transports are local fixtures."""
from contextlib import ExitStack, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Event
from time import time
import unittest
from unittest.mock import Mock, patch

from eth_utils import keccak

import metis_cli
from dex.netswap import cli
import metis_service as service
from dex.netswap import NetSwap
from dex.netswap.execution import Journal
from dex.netswap.journal import NetSwapJournal
from dex.netswap.normal import ReadinessError, account_files, execution_history
from dex.netswap.worker import MetisWorker
from execution_journal import execution_ownership
from kucoin.client import KuCoin
from kucoin.orders import Orders
from lock_fixture import isolated_lock
from test_kucoin import Rest, OrderPort
from test_metis_dual_pair import DualRelay
from test_netswap import KEY, WALLET


class OperatorTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(TemporaryDirectory()))
        self.path = self.root / "service.json"
        self.path.write_text('{"mode":"Dry-Run","usdc":{}}')
        self.source = self.root / "credentials"
        self.source.mkdir()
        (self.root / "readonly.env").write_text(f"METIS_ACCOUNT_ADDRESS={WALLET}\n")
        (self.source / "metis-signing-key").write_text(KEY.hex())
        (self.source / "kucoin-order").write_text(json.dumps(
            dict(key="fake", secret="test-only-hidden", passphrase="fixture")))
        (self.source / "kucoin-uid").write_text("1234")
        self.paths = {name: str(self.root / name) for name in NetSwapJournal.LEGACY}
        Journal(self.paths["netswap"])
        Orders(self.paths["kucoin"], None, None)
        self.journal = NetSwapJournal(self.paths)
        self.manifest = self.root / "journals.json"
        self.manifest.write_text(json.dumps(self.paths))
        stack.enter_context(patch.multiple(cli, CONFIG=self.path, STATE=self.root))
        stack.enter_context(patch.object(metis_cli, "INSTALLED_MARKER", self.root / "installed"))
        stack.enter_context(isolated_lock(self.root))
        self.output = stack.enter_context(redirect_stdout(StringIO()))
        self.active = False
        self.actions = []
        stack.enter_context(patch.object(cli, "service_state",
                                        side_effect=lambda: "active" if self.active else "inactive"))
        stack.enter_context(patch.object(cli, "control", side_effect=self.control))
        stack.enter_context(patch.object(cli, "clean_stop", return_value=True))

    def control(self, action):
        self.actions.append((action, self.mode()))
        self.active = action != "stop"

    def mode(self):
        return service.config(self.path)[0].mode

    def choose(self, value):
        with patch("builtins.input", return_value=value):
            cli.select_mode()

    def test_stopped_normal_then_start(self):
        self.choose("2")
        self.assertEqual(self.mode(), "Normal")
        self.assertEqual(self.actions, [])
        cli.action("start")
        self.assertEqual(self.actions, [("start", "Normal")])

    def test_running_both_transitions_and_noop(self):
        self.active = True
        self.choose("2")
        self.choose("2")
        self.choose("1")
        self.assertEqual(self.actions, [("stop", "Dry-Run"), ("start", "Normal"),
                                        ("stop", "Normal"), ("start", "Dry-Run")])

    def test_pending_refuses_switch_without_mutating_history(self):
        self.choose("2")
        self.active = True
        with sqlite3.connect(self.paths["kucoin"]) as db:
            db.execute("INSERT INTO arb_trades VALUES ('t','METIS','buy','{}','[]','ACTIVE',NULL,NULL,NULL,NULL)")
        with self.assertRaisesRegex(ReadinessError, "pending or unknown"):
            self.choose("1")
        self.assertEqual(self.actions, [("stop", "Normal")])
        self.assertEqual(self.mode(), "Normal")
        self.assertEqual(self.journal.open()[0]["id"], "t")

    def test_stop_failure_does_not_change_mode(self):
        self.active = True
        with patch.object(cli, "control"), self.assertRaisesRegex(ReadinessError, "shutdown"):
            self.choose("2")
        self.assertEqual(self.mode(), "Dry-Run")

    def test_normal_edits_atomic_and_mode_shared(self):
        self.choose("2")
        cli.edit(self.path, "usdc.amount", "25")
        cli.edit(self.path, "profit_threshold", "0.17")
        saved = self.path.read_bytes()
        for field, value in (("usdc.mode", "Dry-Run"), ("mode", "Dry-Run"), ("interval", "0"),
                             ("usdc.amount", "NaN"), ("retry_interval", "-2")):
            with self.assertRaises(ValueError):
                cli.edit(self.path, field, value)
            self.assertEqual(self.path.read_bytes(), saved)
        settings, _ = service.config(self.path)
        self.assertEqual((settings.mode, settings.amount, settings.usdc.amount), ("Normal", 50, 25))
        self.assertFalse(hasattr(settings.usdc, "mode"))

    def test_shared_transaction_controls(self):
        settings, _ = service.config(self.path)
        self.assertEqual((settings.slippage_bps, settings.deadline, str(settings.fee_cap)), (1, 30, "0.01"))
        with patch("builtins.input", side_effect=["5", "slippage_bps", "2", "5", "deadline", "45",
                                                   "5", "fee_cap", "0.02", "0"]):
            cli.menu()
        settings, _ = service.config(self.path)
        for route in (settings, settings.usdc):
            self.assertEqual((route.slippage_bps, route.deadline, str(route.fee_cap)), (2, 45, "0.02"))
        saved = self.path.read_bytes()
        for field, value in (("slippage_bps", "-1"), ("slippage_bps", "10000"), ("deadline", "0"),
                             ("fee_cap", "0"), ("fee_cap", "NaN"), ("usdc.fee_cap", "0.03")):
            with self.assertRaises(ValueError):
                cli.edit(self.path, field, value)
            self.assertEqual(self.path.read_bytes(), saved)
        self.assertEqual(self.actions, [])

    def test_menu_add_remove_peer_and_no_pair_entries(self):
        prompts = []
        peer = Mock()
        def visit(keys):
            answers = iter(keys)
            def answer(prompt):
                prompts.append(prompt)
                return next(answers)
            with patch("builtins.input", side_effect=answer):
                metis_cli.menu()
        with patch.dict(metis_cli.DEXES, {"Fixture": "test_peer"}), patch.dict("sys.modules", {"test_peer": peer}):
            visit(["6", "5", "6", "0", "0", "0"])
        peer.menu.assert_called_once()
        visit(["5", "0", "0"])
        self.assertIn("6. Fixture", prompts[0])
        self.assertIn("7. Read-only DEX diagnostics", prompts[0])
        self.assertIn("6. Read-only DEX diagnostics", prompts[-1])
        self.assertNotIn("Fixture", prompts[-1])
        self.assertEqual(prompts[2], prompts[-2])
        self.assertIn("5. NetSwap", prompts[-1])
        self.assertIn("Status: Stopped", prompts[-2])
        self.assertIn("EXECUTION MODE", prompts[3])
        self.assertNotIn("METIS/", "".join(prompts))

    def test_missing_credential_does_not_interrupt_running_dry_run(self):
        self.active = True
        for path in self.source.iterdir():
            data = path.read_bytes()
            path.unlink()
            with self.assertRaisesRegex(ReadinessError, path.name):
                self.choose("2")
            path.write_bytes(data)
        self.assertEqual(self.mode(), "Dry-Run")
        self.assertEqual(self.actions, [])

    def test_bad_account_and_invalid_settings_never_echo_secrets(self):
        with self.assertRaisesRegex(ReadinessError, "does not match"):
            account_files(self.source, "0x" + "00" * 20)
        (self.source / "kucoin-order").write_text('{"secret":"test-only-hidden"}')
        with patch("builtins.input", side_effect=["5", "6", "2", "1", "0", "0"]):
            metis_cli.menu()
        self.assertIn("Invalid KuCoin", self.output.getvalue())
        self.path.write_text('{"mode":"Normal","secret":"test-only-hidden"}')
        with patch("builtins.input", side_effect=["5", "5", "0", "0"]):
            metis_cli.menu()
        self.assertNotIn("test-only-hidden", self.output.getvalue())
        self.assertNotIn(KEY.hex(), self.output.getvalue())
        self.assertFalse(self.actions)

    def test_missing_journal_never_creates_empty_history(self):
        Path(self.paths["netswap"]).unlink()
        with self.assertRaisesRegex(ReadinessError, "netswap"):
            execution_history(self.manifest, read_only=False)
        self.assertFalse(Path(self.paths["netswap"]).exists())

    def test_dry_run_never_constructs_submission_ports(self):
        with patch("metis_service.serve_normal") as normal, patch(
                "metis_service.worker_logging", return_value=(Mock(), Mock())), patch(
                "metis_service._metis_worker", side_effect=ValueError("offline")), self.assertRaises(ValueError):
            service.serve(self.path, self.root, Event())
        normal.assert_not_called()

    @patch("connection_config.slot", return_value="primary")
    def test_cli_normal_service_submits_synthetic_pair_and_recovers_without_resend(self, _fixture_slot):
        self.choose("2")
        for path in self.source.iterdir():
            (self.root / ("account_" + path.name)).write_bytes(path.read_bytes())
        relay, writer, orders = DualRelay(), Mock(), OrderPort()
        orders.fee = "0.047"
        packet = b"synthetic unsigned bytes"
        identity = "0x" + keccak(packet).hex()
        writer.make_request.side_effect = [{"result": "0x440"}, {"result": identity}]
        log = Mock()
        routes = []
        def order_port(settings, credentials, gate):
            self.assertEqual(credentials.version, "3")
            orders.gate = gate
            return orders

        def run():
            stop = Event()
            base = MetisWorker(NetSwap(relay, None), WALLET, logger=log)
            client = KuCoin(rest=Rest(time))
            from dex.netswap.normal import NormalWorker
            original = NormalWorker.tick
            def cycle(worker, **kwargs):
                routes.append(tuple(worker.routes))
                if not kwargs["draining"]:
                    result = original(worker, **kwargs)
                    stop.set()
                    return result
                return original(worker, **kwargs)
            def sign(intent, fee, wallet, nonce, load):
                self.assertEqual(load(), KEY.hex())
                return identity, packet
            def wait(_):
                if not stop.is_set():
                    stop_real_wait(0.01)
            stop_real_wait = stop.wait
            with patch.dict(os.environ, {"CREDENTIALS_DIRECTORY": str(self.root)}), execution_ownership() as held, patch(
                    "metis_service._metis_worker", return_value=base), patch(
                    "metis_service._market", return_value=client), patch(
                    "logging_utils.worker_logging", return_value=(log, Mock())), patch(
                    "dex.netswap.normal.HTTPProvider", return_value=writer), patch(
                    "dex.netswap.normal.ClassicOrderPort", side_effect=order_port), patch(
                    "dex.netswap.adapter.sign_intent", side_effect=sign), patch(
                    "dex.netswap.normal.MetisPort.receipt", return_value=None), patch.object(
                    NormalWorker, "tick", cycle), patch.object(stop, "wait", side_effect=wait):
                from threading import Timer
                watchdog = Timer(3, stop.set)
                watchdog.start()
                try:
                    service.serve(self.path, self.root, stop, ownership=held)
                finally:
                    watchdog.cancel()
                self.assertFalse(orders.gate())

        run()
        self.assertEqual([call.args[0] for call in writer.make_request.call_args_list],
                         ["eth_chainId", "eth_sendRawTransaction"])
        self.assertEqual(len(orders.sent), 0)
        self.assertTrue(all(pair == ("METIS", "METIS/m.USDC") for pair in routes))
        self.assertEqual(len(self.journal.open()), 1)
        run()
        self.assertEqual(len(orders.sent), 0)
        self.assertEqual(writer.make_request.call_count, 2)
        self.assertEqual(len(self.journal.open()), 1)
        self.assertNotIn("test-only-hidden", str(log.method_calls))

    def test_failed_systemd_stop_result_keeps_saved_mode(self):
        self.active = True
        with patch.object(cli, "clean_stop", return_value=False), self.assertRaises(ReadinessError):
            self.choose("2")
        self.assertEqual(self.mode(), "Dry-Run")
        self.assertEqual(self.actions, [("stop", "Dry-Run")])

    def test_unavailable_peer_does_not_block_bot_controls(self):
        entries = {"Missing": "test_absent_dex", "NetSwap": "dex.netswap.cli"}
        with patch.dict(metis_cli.DEXES, entries, clear=True), patch("builtins.input", side_effect=["4", "0"]):
            metis_cli.menu()
        self.assertIn("Missing controls unavailable", self.output.getvalue())
        self.assertIn("NetSwap Status: Stopped", self.output.getvalue())
        self.assertEqual(self.actions, [])

    def test_invalid_runtime_credentials_sanitized_in_service_log(self):
        self.choose("2")
        (self.root / "account_kucoin-uid").write_text("1234")
        (self.root / "account_kucoin-order").write_text("test-only-hidden")
        log = Mock()
        base = MetisWorker(NetSwap(DualRelay(), None), WALLET, logger=log)
        with patch.dict(os.environ, {"CREDENTIALS_DIRECTORY": str(self.root)}), execution_ownership() as held, patch(
                "metis_service._metis_worker", return_value=base), patch(
                "logging_utils.worker_logging", return_value=(log, Mock())), self.assertRaisesRegex(
                ReadinessError, "Invalid KuCoin"):
            service.serve(self.path, self.root, Event(), ownership=held)
        log.error.assert_called_once()
        self.assertNotIn("test-only-hidden", str(log.method_calls))

    @patch("connection_config.slot", return_value="primary")
    def test_running_normal_applies_settings_and_fences_old_session(self, _fixture_slot):
        from dex.netswap.normal import NormalWorker
        self.choose("2")
        for path in self.source.iterdir():
            (self.root / ("account_" + path.name)).write_bytes(path.read_bytes())
        log = Mock()
        base = MetisWorker(NetSwap(DualRelay(), None), WALLET, logger=log)
        client = KuCoin(rest=Rest(time))
        stop = Event()
        snapshots = []

        def observe(worker, **kwargs):
            if kwargs["draining"]:
                return
            snapshots.append(tuple(route.amount for _, route in worker.routes.values()))
            self.assertTrue(worker.session.authorized())
            if len(snapshots) == 1:
                cli.edit(self.path, "usdc.amount", "25")
                self.assertFalse(worker.session.authorized())
            else:
                stop.set()

        wait = stop.wait
        with patch.dict(os.environ, {"CREDENTIALS_DIRECTORY": str(self.root)}), execution_ownership() as held, patch(
                "metis_service._metis_worker", return_value=base), patch(
                "metis_service._market", return_value=client), patch(
                "logging_utils.worker_logging", return_value=(log, Mock())), patch.object(
                NormalWorker, "tick", observe), patch.object(stop, "wait", side_effect=lambda _: wait(.01)):
            from threading import Timer
            watchdog = Timer(3, stop.set)
            watchdog.start()
            try:
                service.serve(self.path, self.root, stop, ownership=held)
            finally:
                watchdog.cancel()
        self.assertEqual(snapshots, [(50, 50), (50, 25)])
        self.assertEqual(self.mode(), "Normal")

    def test_classic_post_rechecks_mode_after_queue(self):
        from kucoin.config import Settings
        from kucoin.execution_transport import ClassicOrderPort
        from kucoin.transport import Unavailable
        credentials = account_files(self.source, WALLET)[1]
        conn = Mock()
        response = conn.getresponse.return_value
        response.status = 200
        response.read.return_value = b'{"code":"200000","data":1000000}'
        gate = Mock(side_effect=[True, False])
        orders = ClassicOrderPort(Settings(), credentials, gate, clock=lambda: 1000, wall=lambda: 1000,
                                  connection=Mock(return_value=conn))
        order = {"clientOid": "fake", "symbol": "METIS-USDT", "side": "buy", "type": "limit",
                 "timeInForce": "FOK", "price": "1", "size": "50"}
        with self.assertRaises(Unavailable):
            orders.submit(order)
        self.assertEqual([call.args[0] for call in conn.request.call_args_list], ["GET"])

    def test_metis_rechecks_quote_expiry_after_chain_read(self):
        from dex.netswap.normal import MetisPort
        from trade_execution import ExecutionSession
        from rpc import RpcError
        self.choose("2")
        clock = [1]
        writer = Mock()
        def chain(*args):
            clock[0] = 2
            return {"result": "0x440"}
        writer.make_request.side_effect = chain
        with execution_ownership() as held:
            session = ExecutionSession(self.journal, held, self.mode, clock=lambda: clock[0])
            session.send_deadline.set(2)
            port = MetisPort(Mock(), session.authorized, writer)
            with self.assertRaises(RpcError):
                port.submit(b"offline")
        writer.make_request.assert_called_once_with("eth_chainId", [])
