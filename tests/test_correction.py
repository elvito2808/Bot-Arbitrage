import errno
import logging
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock
from decimal import Decimal

from dex.netswap.config import Settings, atomic
from dex.netswap.worker import MetisWorker
from execution_model import Status
from logging_utils import worker_logging
from rpc import RpcError
from workers import reload_values

ACCOUNT = "0x" + "01" * 20


class WorkerControlsTest(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.dex = Mock(settings=Settings())

    def test_worker_reload_validation_and_pacing(self):
        worker = MetisWorker(self.dex, ACCOUNT, clock=lambda: self.now)
        with self.assertRaisesRegex(RpcError, "Normal is disabled"):
            worker.control("RELOAD", {"mode": "Normal"})
        with self.assertRaises(ValueError):
            worker.control("RELOAD", {"rpc": "new endpoint"})
        with self.assertRaises(ValueError):
            worker.control("RELOAD", {"interval": 0, "enabled": False})
        self.assertTrue(self.dex.settings.enabled)
        self.assertEqual(worker.control("RELOAD", reload_values({"interval": 12, "amount": "50"})), "APPLIED")
        stop = Mock()
        stop.is_set.side_effect = [False, False, True]
        worker.run(stop)
        self.assertEqual([call.args for call in stop.wait.call_args_list], [(12,), (12,)])
        self.assertEqual(self.dex.balances.call_count, 1)
        self.now += self.dex.settings.balance_interval
        worker.tick()
        self.assertEqual(self.dex.balances.call_count, 2)

    def test_reloads_wait_for_reconciliation(self):
        execution = Mock(dex=self.dex, wallet=ACCOUNT)
        execution.pending.side_effect = [True, True, True, False]
        execution.reconcile.side_effect = [Status.UNKNOWN, Status.SUCCESS]
        worker = MetisWorker(self.dex, ACCOUNT, execution=execution)
        self.assertEqual(worker.control("RELOAD", {"enabled": False}), "DEFERRED")
        self.assertEqual(worker.tick().receipt, Status.UNKNOWN)
        self.assertTrue(self.dex.settings.enabled)
        self.assertEqual(worker.tick().receipt, Status.SUCCESS)
        self.assertIsNone(worker.tick().quote)
        self.assertFalse(self.dex.settings.enabled)

    def test_configuration_and_conversions(self):
        self.assertEqual(atomic(Decimal("0.000001"), 10**6), 1)
        for kwargs in ({"amount": Decimal("1e-19")}, {"fee_cap": Decimal("NaN")},
                       {"slippage_bps": 10000}, {"interval": True}, {"amount": Decimal("0")}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                Settings(**kwargs)

    def test_process_cannot_open_sockets(self):
        with self.assertRaises(PermissionError) as error:
            socket.socket()
        self.assertEqual(error.exception.errno, errno.EPERM)

    def test_worker_files_and_retention(self):
        with TemporaryDirectory() as folder:
            log, trade = worker_logging("TEST", folder, "DEBUG")
            for handler in (*log.logger.handlers, *trade.logger.handlers):
                self.addCleanup(handler.close)
            log.debug("reserves collected")
            log.error("synthetic failure")
            trade.info("synthetic result")
            logs = Path(folder) / "TEST"
            self.assertIn("reserves collected", (logs / "arbitrage_bot.log").read_text())
            self.assertIn("synthetic failure", (logs / "errors.log").read_text())
            self.assertIn("synthetic result", (logs / "trades.log").read_text())
            self.assertEqual(log.logger.handlers[0].backupCount, 7)
            self.assertEqual(log.logger.handlers[1].level, logging.ERROR)
            self.assertEqual(log.logger.handlers[1].backupCount, 0)


if __name__ == "__main__":
    unittest.main()
