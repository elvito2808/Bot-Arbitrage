import csv
from decimal import Decimal
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from main_bot import run_workers
from paper_trading import PaperLedger, paper_summary, read_balances, write_trades_csv
from paper_fee_samples import read_samples
from dex.netswap.client import ABI, calldata
from dex.netswap.config import M_USDT, METIS, ROUTER
from simulation_reporting import SimulationReport
from tools.simulation_24h import main as run_24h, totals


class SimulationReportingTests(unittest.TestCase):
    def test_partial_opportunities_do_not_contribute_to_profit(self):
        with TemporaryDirectory() as directory:
            report = SimulationReport(directory)
            for status, estimate, subtotal in (
                ("estimated", Decimal("0.34"), Decimal("0.34")),
                ("partial", None, Decimal("0.70")),
                ("partial", None, Decimal("-1")),
                ("estimated", Decimal("0.15"), Decimal("0.15")),
            ):
                result = SimpleNamespace(status=status, estimated_profit=estimate, profit=None,
                                         subtotal=subtotal, bounded_profit=None,
                                         funding="insufficient", reasons=())
                report.assessment("METIS", "buy / sell", None, None, result, Decimal("0.15"))
            snapshot = totals(directory)
            self.assertEqual(snapshot["opportunities"], 1)
            self.assertEqual(snapshot["candidates_missing_costs"], 1)
            self.assertEqual(snapshot["sum_independent_estimated_profit_usdt"], Decimal("0.34"))
            self.assertEqual(snapshot["workers"]["METIS"]["opportunity_funding"]["insufficient"], 1)

    def test_worker_failure_is_reported_and_stops_the_supervised_child(self):
        worker = Mock()
        worker.run.side_effect = RuntimeError("synthetic error")
        stop = Event()
        on_failure = Mock()
        self.assertTrue(run_workers([worker], stop, on_worker_failure=on_failure))
        self.assertTrue(stop.is_set())
        self.assertIs(on_failure.call_args.args[0], worker)
        self.assertIsInstance(on_failure.call_args.args[1], RuntimeError)

    def test_supervisor_records_restart_and_stops_at_original_deadline(self):
        first, second = Mock(pid=11, returncode=1), Mock(pid=12)
        first.poll.return_value = 1
        second.poll.return_value = None
        clock = [0]
        timing = Mock()
        timing.is_set.return_value = False

        def wait(seconds):
            clock[0] += 86400 if seconds == 1 else seconds
            return False

        timing.wait.side_effect = wait
        with TemporaryDirectory() as parent:
            directory = Path(parent) / "run"
            with patch("sys.argv", ["simulation_24h", "--directory", str(directory)]), patch(
                "tools.simulation_24h.subprocess.Popen", side_effect=[first, second]
            ) as start, patch("tools.simulation_24h.monotonic", side_effect=lambda: clock[0]), patch(
                "tools.simulation_24h.Event", return_value=timing
            ), patch("tools.simulation_24h.signal.signal"):
                self.assertEqual(run_24h(), 0)
            report = json.loads((directory / "summary.json").read_text())
            restart = json.loads((directory / "errors.jsonl").read_text())
            self.assertTrue(report["completed_24h"])
            self.assertEqual(report["restart_attempts"], 1)
            self.assertEqual(restart["child_pid"], 11)
            self.assertEqual(restart["exit_code"], 1)
            second.terminate.assert_called_once()
            self.assertEqual(start.call_count, 2)

    def test_paper_inventory_is_atomic_limited_and_preserved_on_restart(self):
        def leg(venue, side, target, gross, stable, costs, stamp):
            return SimpleNamespace(venue=venue, base="METIS", side=side, target=Decimal(target),
                                   gross=Decimal(gross), stable=stable, asset_costs=costs, notes=(),
                                   required=(), funding_blocks=(), source="snapshot",
                                   source_timestamp=stamp, expires=10)

        buy = leg("NetSwap", "buy", "1000", "45", "m.USDT", (("METIS", Decimal("1")),), "0x3")
        sell = leg("KuCoin", "sell", "1000", "47", "USDT", (("USDT", Decimal("0.05")),), 150)
        result = SimpleNamespace(estimated_profit=Decimal("1.9"), profit=None)
        with TemporaryDirectory() as directory:
            config = Path(directory) / "balance.json"
            config.write_text(json.dumps({"NetSwap": {"METIS": "10", "m.USDT": "45"},
                                          "KuCoin": {"METIS": "2000", "USDT": "0"}}))
            path = Path(directory) / "paper.sqlite3"
            initial = read_balances(config)
            ledger = PaperLedger(path, initial)
            self.assertEqual(ledger.trade("METIS", "buy", buy, sell, result, Decimal(".15"), lambda: 1),
                             "filled_dry_run")
            ledger = PaperLedger(path, initial)
            self.assertEqual(ledger.trade("METIS", "buy", buy, sell, result, Decimal(".15"), lambda: 1),
                             "already_recorded")
            sell.source_timestamp = 151
            self.assertEqual(ledger.trade("METIS", "buy", buy, sell, result, Decimal(".15"), lambda: 1),
                             "insufficient_paper_funds")
            report = paper_summary(path)
            self.assertEqual(report["balances"]["NetSwap"], {"METIS": "1009", "m.USDT": "0"})
            self.assertEqual(report["balances"]["KuCoin"]["USDT"], "46.95")
            daily, = report["daily_utc"].values()
            self.assertEqual((daily["trades"], daily["pnl_usdt"]), (1, Decimal("1.9")))

            changed = initial | {"NetSwap": {"METIS": Decimal(0), "m.USDT": Decimal(0)}}
            ledger = PaperLedger(path, changed, reset_on_shortfall=True)
            self.assertEqual(ledger.trade("METIS", "buy", buy, sell, result, Decimal(".15"), lambda: 1),
                             "filled_dry_run")
            self.assertEqual(ledger.trade("METIS", "buy", buy, sell, result, Decimal(".15"), lambda: 1),
                             "already_recorded")
            sell.source_timestamp = 152
            buy.gross = Decimal(46)
            self.assertEqual(ledger.trade("METIS", "buy", buy, sell, result, Decimal(".15"), lambda: 1),
                             "insufficient_paper_funds")
            self.assertEqual(paper_summary(path)["balances"], report["balances"])
            output = StringIO()
            write_trades_csv(path, output)
            first, second = csv.DictReader(StringIO(output.getvalue()))
            self.assertEqual(first["balance_reset_utc"], "")
            self.assertTrue(second["balance_reset_utc"])
            self.assertEqual(second["pnl_usdt"], "1.9")
            self.assertNotEqual(first["dry_run_hash"], second["dry_run_hash"])
            self.assertEqual(json.loads(second["balances_restored"])["NetSwap"]["m.USDT"], "45")
            self.assertEqual(json.loads(second["balances_before_reset"])["NetSwap"]["m.USDT"], "0")


    def test_reference_fee_checks_success_and_swap_route(self):
        rpc = Mock()
        dex = SimpleNamespace(rpc=rpc)
        identity, block_hash = "0x" + "34" * 32, "0x" + "56" * 32
        method = "swapTokensForExactMetis"
        tx = {"hash": identity, "to": ROUTER, "blockHash": block_hash, "blockNumber": "0x2",
              "input": "0x" + calldata(method, 1000, 4500, [M_USDT, METIS], ROUTER, 300).hex()}
        settled = SimpleNamespace(succeeded=True, block_hash=block_hash, network_fee=1000)
        rpc.return_value = tx

        def estimate():
            return read_samples(dex, "buy", [identity], router=ROUTER, methods={"buy": method}, abi=ABI,
                                selector=lambda _: bytes.fromhex(tx["input"][2:10]),
                                route={"buy": (M_USDT, METIS)}, path_index={"buy": 2},
                                finalized=lambda _: settled)

        self.assertEqual(estimate(), (1000, 1))
        settled.succeeded = False
        self.assertIsNone(estimate())
        settled.succeeded = True
        tx["input"] = "0x" + calldata(method, 1000, 4500, [METIS, M_USDT], ROUTER, 300).hex()
        self.assertIsNone(estimate())
