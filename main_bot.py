"""Owner-run read-only Workers with independent cycles and explicit SIGHUP reload."""

import argparse
import json
import os
from pathlib import Path
import signal
from threading import Event, Thread
from time import monotonic

from dotenv import load_dotenv

from dex.netswap import Deployment, NetSwap
from dex.netswap.config import CHAIN_ID as METIS_CHAIN_ID
from dex.netswap.worker import MetisWorker
from dex.saucerswap import SaucerSwap
from config import rpc_endpoint
from dex.saucerswap.rpc import ReadOnlyRpc
from hbar_simulation import IntegratedHbarWorker
from metis_simulation import IntegratedMetisWorker
from kucoin.client import KuCoin
from kucoin.config import Settings as KuCoinSettings
from kucoin.transport import ClassicRest, Credentials
from logging_utils import worker_logging
from workers import HbarWorker, reload_values
from paper_trading import PaperLedger, read_balances
from paper_fee_samples import load_hashes
from simulation_reporting import SimulationErrorHandler, SimulationReport


def _metis_worker(logger, *, trace_logger=None):
    manifest = os.getenv("METIS_DEPLOYMENT_FILE")
    deployment = Deployment(**json.loads(Path(manifest).read_text())) if manifest else None
    options = {"trace_logger": trace_logger} if trace_logger is not None else {}
    dex = NetSwap(ReadOnlyRpc(rpc_endpoint("metis"), **options), deployment, logger=logger)
    return MetisWorker(dex, os.getenv("METIS_ACCOUNT_ADDRESS", ""), logger=logger)


def _hbar_worker(logger):
    rpc = ReadOnlyRpc(rpc_endpoint("hedera"))
    return HbarWorker(SaucerSwap(rpc, logger=logger), os.getenv("HEDERA_ACCOUNT_ADDRESS", ""), logger=logger)


def _market(private_balances):
    settings = KuCoinSettings()
    credentials = None
    if private_balances:
        try:
            credentials = Credentials.from_env()
        except ValueError:
            # Public market data remains usable; private observations stay unknown.
            pass
    return KuCoin(settings, ClassicRest(settings, credentials))


def _reload(worker, path, logger, *, initial=False):
    try:
        if path:
            changes = reload_values(json.loads(path.read_text()))
            if initial:
                worker.control("RELOAD", changes)
            else:
                worker.request_reload(changes)
    except (OSError, ValueError, RuntimeError, TypeError):
        logger.error("Invalid Worker RELOAD configuration")
        return False
    return True


def _join(threads, timeout):
    deadline = monotonic() + timeout
    for thread in threads:
        thread.join(max(0, deadline - monotonic()))
    return all(not thread.is_alive() for thread in threads)


def run_workers(workers, stop, *, auxiliaries=(), wake_reload=(), shutdown_timeout=15, on_worker_failure=None):
    def run(worker):
        try:
            worker.run(stop)
            if on_worker_failure is not None and not stop.is_set():
                raise RuntimeError("Worker exited before shutdown")
        except Exception as error:
            if getattr(worker, "logger", None):
                worker.logger.error("Worker stopped after an unexpected failure (%s)", type(error).__name__)
            if on_worker_failure is not None:
                try:
                    on_worker_failure(worker, error)
                finally:
                    stop.set()

    threads = [Thread(target=run, args=(worker,), daemon=True) for worker in workers]
    running = []
    try:
        for thread in (*auxiliaries, *threads):
            thread.start()
            running.append(thread)
        while any(thread.is_alive() for thread in threads) and not stop.wait(0.1):
            pass
    finally:
        stop.set()
        for event in wake_reload:
            event.set()
        joined = _join(running, shutdown_timeout)
    return joined


class _FeedLog:
    def __init__(self, logs):
        self.logs = logs

    def info(self, message):
        for log in self.logs:
            log.info(message)

    def warning(self, message):
        for log in self.logs:
            log.warning(message)

    def debug(self, message):
        for log in self.logs:
            log.debug(message)


def _run_workers_cli(*, execution_factory=None, metis_only=True):
    parser = argparse.ArgumentParser(description="Run HBAR and optionally METIS in Simulation")
    parser.add_argument("--settings", type=Path, help="HBAR JSON settings")
    parser.add_argument("--metis-settings", type=Path, help="METIS JSON settings")
    parser.add_argument("--metis-only", action="store_true")
    parser.add_argument("--integrated-hbar", action="store_true", help="read-only SaucerSwap and KuCoin HBAR")
    parser.add_argument("--integrated", action="store_true", help="run both read-only DEX/KuCoin workers")
    parser.add_argument("--integrated-metis", action="store_true", help="read-only NetSwap and KuCoin METIS")
    parser.add_argument("--kucoin-balances", action="store_true", help="enable Classic read-only balances")

    parser.add_argument("--simulation-report-dir", type=Path, help="persist read-only Simulation results")
    parser.add_argument("--paper-reset-balances", action="store_true",
                        help="restore initial Dry-Run balances when an eligible trade cannot be funded")
    parser.add_argument("--paper-balances", type=Path, help="initial Dry-Run venue balances JSON")
    parser.add_argument("--paper-fee-samples", type=Path)
    options = parser.parse_args()
    if metis_only:
        if options.integrated_hbar or options.settings:
            parser.error("HBAR disabled for this release")
        if options.integrated:
            options.integrated, options.integrated_metis = False, True
        if not options.integrated_metis:
            options.metis_only = True
    integrated = options.integrated or options.integrated_hbar or options.integrated_metis
    if sum((options.integrated, options.integrated_hbar, options.integrated_metis, options.metis_only)) > 1:
        parser.error("choose one worker selection switch")
    if options.integrated_hbar and options.metis_settings:
        parser.error("use --integrated for both settings files")
    if options.kucoin_balances and not integrated:
        parser.error("--kucoin-balances requires an integrated worker")
    if options.simulation_report_dir and (not integrated or execution_factory is not None):
        parser.error("--simulation-report-dir requires public Simulation workers")
    load_dotenv()
    report = SimulationReport(options.simulation_report_dir) if options.simulation_report_dir else None

    ledger = None
    hashes = {}
    if options.paper_reset_balances and not options.paper_balances:
        parser.error("--paper-reset-balances requires --paper-balances")
    if options.paper_fee_samples and not options.paper_balances:
        parser.error("--paper-fee-samples requires --paper-balances")
    if options.paper_balances:
        if report is None:
            parser.error("--paper-balances requires --simulation-report-dir")
        try:
            if options.paper_fee_samples:
                hashes = load_hashes(options.paper_fee_samples)
            ledger = PaperLedger(report.directory / "paper.sqlite3", read_balances(options.paper_balances),
                                 reset_on_shortfall=options.paper_reset_balances)
        except ValueError as error:
            parser.error(str(error))

    specs = []
    if integrated:
        try:
            market = _market(options.kucoin_balances)
        except (OSError, ValueError, RuntimeError):
            parser.error("invalid shared KuCoin configuration")

        def build_integrated(build, cls, log, **observation):
            standalone = build(log)
            return cls(standalone.dex, standalone.wallet, market, **observation,
                       private_balances=options.kucoin_balances,
                       observe_account_fees=options.kucoin_balances, public_fee_estimates=True, logger=log)

        if not options.integrated_metis:
            specs.append(("HBAR", 295, lambda log: build_integrated(
                _hbar_worker, IntegratedHbarWorker, log, relay_fee_diagnostic=True
            ),
                          options.settings))
        if not options.integrated_hbar:
            specs.append(("METIS", METIS_CHAIN_ID,
                          lambda log: build_integrated(_metis_worker, IntegratedMetisWorker, log, public_observation=True),
                          options.metis_settings))
    else:
        if not options.metis_only:
            specs.append(("HBAR", 295, _hbar_worker, options.settings))
        if options.metis_only or options.metis_settings or os.getenv("METIS_ACCOUNT_ADDRESS"):
            specs.append(("METIS", METIS_CHAIN_ID, _metis_worker, options.metis_settings))
    active = []
    for name, chain_id, build, path in specs:
        log_options = {"directory": report.directory / "logs"} if report else {}
        log, trades = worker_logging(name, chain_id=chain_id, **log_options)
        if report:
            log.logger.addHandler(SimulationErrorHandler(report))
        try:
            worker = build(log)
            if report:
                worker.simulation_report = report
                worker.paper_ledger = ledger
                worker.paper_fee_hashes = hashes.get(worker.base, {})
            if integrated and execution_factory is not None:
                worker.bind_execution(execution_factory(worker, trades))
        except (OSError, ValueError, RuntimeError, KeyError, TypeError):
            log.error("Invalid Worker wallet, RPC URL or deployment settings")
            continue
        if _reload(worker, path, log, initial=True):
            active.append((worker, path, log))
    if not active or (report and len(active) != len(specs)):
        if report:
            report.append("errors.jsonl", event="restart_trigger", reason="requested Worker could not start")
        return 2

    stop = Event()
    reload_events = [Event() for _ in active]

    def request_reload(*_):
        for event in reload_events:
            event.set()

    def process_requests(worker, path, logger, requested):
        while not stop.is_set():
            requested.wait()
            requested.clear()
            if not stop.is_set():
                _reload(worker, path, logger)

    signal.signal(signal.SIGHUP, request_reload)
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    auxiliary = [Thread(target=process_requests, args=(*spec, event), daemon=True)
                 for spec, event in zip(active, reload_events)]
    if integrated:
        auxiliary.append(Thread(target=market.run, args=(stop, _FeedLog([log for _, _, log in active])),
                                kwargs={"symbols": tuple(worker.symbol for worker, _, _ in active)},
                                daemon=True))
    worker_failed = Event()

    def on_worker_failure(worker, error):
        worker_failed.set()
        report.append("errors.jsonl", event="restart_trigger", worker=worker.base,
                      reason="unexpected Worker failure", error_type=type(error).__name__)

    recovery = {"on_worker_failure": on_worker_failure} if report else {}
    if not run_workers([worker for worker, _, _ in active], stop, auxiliaries=auxiliary,
                       wake_reload=reload_events, **recovery):
        for _, _, log in active:
            log.error("Shutdown deadline reached with an unfinished read-only task")
        if report:
            report.append("errors.jsonl", event="restart_trigger", reason="Worker shutdown deadline reached")
        return 1
    return 1 if worker_failed.is_set() else 0


def main(*, execution_factory=None):
    return _run_workers_cli(execution_factory=execution_factory)


if __name__ == "__main__":
    raise SystemExit(main())
