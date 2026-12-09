"""Persist real-quote Simulation assessments and summarize the run."""

from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
import json
import logging
import os
from pathlib import Path
from threading import Lock


def append_event(path, event):
    event = {"time": datetime.now(timezone.utc).isoformat(), "pid": os.getpid(), **event}
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(event, default=str, ensure_ascii=False) + "\n")


class SimulationReport:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.lock = Lock()

    def append(self, filename, **event):
        with self.lock:
            append_event(self.directory / filename, event)

    def assessment(self, worker, direction, buy, sell, result, threshold):
        estimate = result.estimated_profit if result.estimated_profit is not None else result.profit
        if estimate is not None and estimate > threshold:
            kind = "opportunity"
        elif result.status == "partial" and result.subtotal is not None and result.subtotal > threshold:
            kind = "candidate_missing_costs"
        else:
            kind = "assessment"

        def leg(item):
            if item is None:
                return None
            return {"venue": item.venue, "source": item.source, "source_timestamp": item.source_timestamp,
                    "volume": item.target, "gross": item.gross, "stable": item.stable,
                    "observed_cost": item.observed_cost}

        self.append("assessments.jsonl", kind=kind, worker=worker, direction=direction,
                    simulation="two_leg_quote_replay" if kind == "opportunity" else None,
                    status=result.status, funding=result.funding, threshold=threshold,
                    estimated_profit=estimate, bounded_profit=result.bounded_profit,
                    partial_subtotal=result.subtotal if result.status == "partial" else None,
                    buy=leg(buy), sell=leg(sell), reasons=result.reasons)
        if result.status == "unknown":
            self.append("errors.jsonl", event="assessment_unavailable", worker=worker,
                        direction=direction, reasons=result.reasons)


class SimulationErrorHandler(logging.Handler):
    def __init__(self, report):
        super().__init__(logging.WARNING)
        self.report = report

    def emit(self, record):
        self.report.append("errors.jsonl", event="application_log", level=record.levelname,
                           worker=getattr(record, "worker", None), message=record.getMessage())


def summary(directory):
    directory = Path(directory)
    totals = {}
    path = directory / "assessments.jsonl"
    if path.exists():
        with path.open(encoding="utf-8") as source:
            for line in source:
                if not line.endswith("\n"):
                    # A killed child can leave its final record incomplete.
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    # A later process may have appended after a partial write.
                    continue
                stats = totals.setdefault(row["worker"], {
                    "assessments": 0, "opportunities": 0, "candidates_missing_costs": 0,
                    "sum_independent_estimated_profit_usdt": Decimal(0), "status": Counter(),
                    "opportunity_funding": Counter(),
                })
                stats["assessments"] += 1
                stats["status"][row["status"]] += 1
                if row["kind"] == "opportunity":
                    stats["opportunities"] += 1
                    stats["sum_independent_estimated_profit_usdt"] += Decimal(row["estimated_profit"])
                    stats["opportunity_funding"][row["funding"]] += 1
                elif row["kind"] == "candidate_missing_costs":
                    stats["candidates_missing_costs"] += 1
    return totals
