"""Supervise a 24-hour read-only run and preserve results across child restarts."""

import argparse
import json
from pathlib import Path
from decimal import Decimal
import signal
import subprocess
import sys
from threading import Event
from time import monotonic

from paper_trading import paper_summary, read_balances, write_trades_csv
from paper_fee_samples import load_hashes
from simulation_reporting import append_event, summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--metis-settings", type=Path, default=Path("examples/metis.json"))
    parser.add_argument("--kucoin-balances", action="store_true")
    reports = parser.add_mutually_exclusive_group()
    reports.add_argument("--report-only", action="store_true")
    reports.add_argument("--trades-csv", action="store_true", help="print completed Dry-Run trades as CSV")
    parser.add_argument("--days", type=int, default=1)
    parser.add_argument("--paper-balances", type=Path)
    parser.add_argument("--paper-fee-samples", type=Path)
    args = parser.parse_args()
    directory = args.directory.resolve()
    if args.trades_csv:
        path = directory / "paper.sqlite3"
        if not path.is_file():
            parser.error(f"Dry-Run database missing: {path}")
        write_trades_csv(path, sys.stdout)
        return 0
    if args.report_only:
        print(json.dumps(totals(directory), indent=2, default=str))
        return 0
    if args.days < 1:
        parser.error("--days must be positive")
    if args.paper_fee_samples and not args.paper_balances:
        parser.error("--paper-fee-samples requires --paper-balances")
    if args.paper_balances:
        try:
            read_balances(args.paper_balances)
            if args.paper_fee_samples:
                load_hashes(args.paper_fee_samples)
        except ValueError as error:
            parser.error(str(error))
    # A fresh directory prevents two supervisors from mixing independent runs.
    directory.mkdir(parents=True, exist_ok=False)
    stop = Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    started = monotonic()
    deadline = started + args.days * 24 * 60 * 60
    command = [sys.executable, "-m", "main_bot", "--integrated", "--simulation-report-dir", str(directory),
               "--settings", "examples/hbar-24h.json", "--metis-settings", str(args.metis_settings)]
    if args.kucoin_balances:
        command.append("--kucoin-balances")
    if args.paper_balances:
        command.extend(("--paper-balances", str(args.paper_balances.resolve())))
    if args.paper_fee_samples:
        command.extend(("--paper-fee-samples", str(args.paper_fee_samples.resolve())))
    sequence = restarts = 0
    with (directory / "process.log").open("a", encoding="utf-8") as output:
        while not stop.is_set() and monotonic() < deadline:
            sequence += 1
            try:
                child = subprocess.Popen(command, stdout=output, stderr=subprocess.STDOUT)
            except OSError as error:
                append_event(directory / "errors.jsonl", {
                    "event": "restart_trigger", "sequence": sequence, "reason": "child start failed",
                    "error_type": type(error).__name__, "errno": error.errno,
                })
            else:
                append_event(directory / "lifecycle.jsonl", {
                    "event": "child_started", "sequence": sequence, "child_pid": child.pid,
                })
                while child.poll() is None and not stop.is_set() and monotonic() < deadline:
                    stop.wait(min(1, max(0, deadline - monotonic())))
                if stop.is_set() or monotonic() >= deadline:
                    if child.poll() is None:
                        child.terminate()
                        try:
                            child.wait(timeout=20)
                        except subprocess.TimeoutExpired:
                            child.kill()
                            child.wait()
                            append_event(directory / "errors.jsonl", {
                                "event": "shutdown_timeout", "child_pid": child.pid,
                            })
                    break
                append_event(directory / "errors.jsonl", {
                    "event": "restart_scheduled", "sequence": sequence, "child_pid": child.pid,
                    "exit_code": child.returncode,
                    "reason": "process exited before the run deadline",
                })
            if stop.wait(min(10, max(0, deadline - monotonic()))) or monotonic() >= deadline:
                break
            restarts += 1
    report = {"started_attempts": sequence, "restart_attempts": restarts,
              "completed_24h": args.days == 1 and monotonic() >= deadline and not stop.is_set(),
              "completed_requested_duration": monotonic() >= deadline and not stop.is_set(),
              "elapsed_seconds": round(monotonic() - started, 3), **totals(directory)}
    (directory / "summary.json").write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8")
    return 0


def totals(directory):
    directory = Path(directory)
    workers = summary(directory)
    return {
        "dry_run": paper_summary(directory / "paper.sqlite3"),
        "opportunities": sum(row["opportunities"] for row in workers.values()),
        "candidates_missing_costs": sum(row["candidates_missing_costs"] for row in workers.values()),
        "sum_independent_estimated_profit_usdt": sum(
            (row["sum_independent_estimated_profit_usdt"] for row in workers.values()), Decimal(0)
        ),
        "workers": workers,
    }


if __name__ == "__main__":
    raise SystemExit(main())
