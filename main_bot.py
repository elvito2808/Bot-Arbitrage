"""Owner-run read-only HBAR Worker with explicit SIGHUP reload."""

import argparse
import json
import os
from pathlib import Path
import signal
from threading import Event, Thread

from dotenv import load_dotenv

from dex.saucerswap import SaucerSwap
from dex.saucerswap.rpc import ReadOnlyRpc
from logging_utils import worker_logging
from workers import HbarWorker, reload_values


def main():
    parser = argparse.ArgumentParser(description="Run the HBAR Worker in Simulation")
    parser.add_argument("--settings", type=Path, help="JSON file applied at startup and on SIGHUP")
    options = parser.parse_args()
    load_dotenv()
    log, _ = worker_logging("HBAR")
    try:
        rpc = ReadOnlyRpc(os.getenv("HEDERA_RPC_URL", ""))
        wallet = os.getenv("HEDERA_ACCOUNT_ADDRESS", "")
        dex = SaucerSwap(rpc, verified_pool_alias=os.getenv("HEDERA_VERIFIED_POOL_ALIAS"), logger=log)
        worker = HbarWorker(dex, wallet, logger=log)
    except ValueError:
        log.error("Invalid public wallet, relay URL or verified alias setting")
        return 2

    def reload_config():
        try:
            if options.settings:
                worker.control("RELOAD", reload_values(json.loads(options.settings.read_text())))
        except (OSError, ValueError, RuntimeError):
            log.error("Invalid Worker RELOAD configuration")
            return False
        return True

    if not reload_config():
        return 2

    stop, reload_requested = Event(), Event()

    def process_requests():
        while not stop.is_set():
            reload_requested.wait()
            reload_requested.clear()
            if not stop.is_set():
                reload_config()

    signal.signal(signal.SIGHUP, lambda *_: reload_requested.set())
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    reload_thread = Thread(target=process_requests, daemon=True)
    reload_thread.start()
    try:
        worker.run(stop)
    finally:
        stop.set()
        reload_requested.set()
        reload_thread.join()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
