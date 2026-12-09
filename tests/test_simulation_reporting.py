from decimal import Decimal
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from main_bot import run_workers
from simulation_reporting import SimulationReport
from tools.simulation_24h import main as run_24h, totals
from workers import reload_values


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
                report.assessment("HBAR", "buy / sell", None, None, result, Decimal("0.15"))
            snapshot = totals(directory)
            self.assertEqual(snapshot["opportunities"], 1)
            self.assertEqual(snapshot["candidates_missing_costs"], 1)
            self.assertEqual(snapshot["sum_independent_estimated_profit_usdt"], Decimal("0.34"))
            self.assertEqual(snapshot["workers"]["HBAR"]["opportunity_funding"]["insufficient"], 1)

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

    def test_soak_profile_uses_1000_hbar_and_simulation_mode(self):
        root = Path(__file__).resolve().parents[1]
        config = reload_values(json.loads((root / "examples/hbar-24h.json").read_text()))
        self.assertEqual(config["amount"], Decimal(1000))
        self.assertEqual(config["mode"], "Simulation")
