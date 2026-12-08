"""Owner-run read-only Workers with independent cycles and explicit SIGHUP reload."""

import argparse
import json
import os
from pathlib import Path
import signal
from threading import Event, Thread

from dotenv import load_dotenv

from dex.netswap import Deployment, NetSwap
from dex.netswap.config import CHAIN_ID as METIS_CHAIN_ID
from dex.netswap.worker import MetisWorker
from dex.saucerswap import SaucerSwap
from dex.saucerswap.rpc import ReadOnlyRpc
from logging_utils import worker_logging
from workers import HbarWorker, reload_values


def _metis_worker(logger):
    deployment = Deployment(**json.loads(Path(os.environ["METIS_DEPLOYMENT_FILE"]).read_text()))
    dex = NetSwap(ReadOnlyRpc(os.getenv("METIS_RPC_URL", "")), deployment, logger=logger)
    return MetisWorker(dex, os.getenv("METIS_ACCOUNT_ADDRESS", ""), logger=logger)


def _hbar_worker(logger):
    rpc = ReadOnlyRpc(os.getenv("HEDERA_RPC_URL", ""))
    dex = SaucerSwap(rpc, verified_pool_alias=os.getenv("HEDERA_VERIFIED_POOL_ALIAS"), logger=logger)
    return HbarWorker(dex, os.getenv("HEDERA_ACCOUNT_ADDRESS", ""), logger=logger)


def _reload(worker, path, logger):
    try:
        if path:
            worker.control("RELOAD", reload_values(json.loads(path.read_text())))
    except (OSError, ValueError, RuntimeError):
        logger.error("Invalid Worker RELOAD configuration")
        return False
    return True


def run_workers(workers, stop):
    threads = [Thread(target=worker.run, args=(stop,)) for worker in workers]
    for thread in threads:
        thread.start()
    try:
        while any(thread.is_alive() for thread in threads) and not stop.wait(0.5):
            pass
    finally:
        stop.set()
        for thread in threads:
            thread.join()


def main():
    parser = argparse.ArgumentParser(description="Run HBAR and optionally METIS in Simulation")
    parser.add_argument("--settings", type=Path, help="HBAR JSON settings")
    parser.add_argument("--metis-settings", type=Path, help="METIS JSON settings")
    parser.add_argument("--metis-only", action="store_true")
    options = parser.parse_args()
    load_dotenv()

    specs = []
    if not options.metis_only:
        specs.append(("HBAR", 295, _hbar_worker, options.settings))
    if options.metis_only or options.metis_settings or os.getenv("METIS_RPC_URL"):
        specs.append(("METIS", METIS_CHAIN_ID, _metis_worker, options.metis_settings))
    active = []
    for name, chain_id, build, path in specs:
        log, _ = worker_logging(name, chain_id=chain_id)
        try:
            worker = build(log)
        except (OSError, ValueError, KeyError, TypeError):
            log.error("Invalid Worker wallet, RPC URL or deployment settings")
            continue
        if _reload(worker, path, log):
            active.append((worker, path, log))
    if not active:
        return 2

    stop, reload_requested = Event(), Event()

    def process_requests():
        while not stop.is_set():
            reload_requested.wait()
            reload_requested.clear()
            if not stop.is_set():
                for worker, path, logger in active:
                    _reload(worker, path, logger)

    signal.signal(signal.SIGHUP, lambda *_: reload_requested.set())
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    reload_thread = Thread(target=process_requests, daemon=True)
    reload_thread.start()
    try:
        run_workers([worker for worker, _, _ in active], stop)
    finally:
        stop.set()
        reload_requested.set()
        reload_thread.join()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
