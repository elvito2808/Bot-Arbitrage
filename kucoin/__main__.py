"""Owner-run standalone Classic Spot Simulation feed."""

import argparse
import json
from pathlib import Path
import signal
from threading import Event, Thread

from dotenv import load_dotenv

from logging_utils import worker_logging
from main_bot import run_workers
from workers import reload_values

from .client import KuCoin
from .config import Settings
from .transport import ClassicRest, Credentials, Unavailable
from .worker import QuoteWorker


def main():
    parser = argparse.ArgumentParser(description="Read-only KuCoin Classic Spot feed")
    parser.add_argument("--hbar-settings", type=Path)
    parser.add_argument("--metis-settings", type=Path)
    parser.add_argument("--balances", action="store_true")
    args = parser.parse_args()
    if args.hbar_settings:
        parser.error("HBAR disabled for this release")
    load_dotenv()
    try:
        settings = Settings()
        rest = ClassicRest(settings, Credentials.from_env() if args.balances else None)
    except ValueError:
        print("Invalid KuCoin environment settings")
        return 2
    client = KuCoin(settings, rest)
    logger, _ = worker_logging("METIS", chain_id="N/A")
    worker = QuoteWorker(client, "METIS-USDT", private_balances=args.balances, logger=logger)
    active = [(worker, args.metis_settings, logger)]

    def apply(entry):
        worker, path, logger = entry
        try:
            if path:
                worker.control("RELOAD", reload_values(json.loads(path.read_text())))
        except (OSError, ValueError, Unavailable):
            logger.error("KuCoin Simulation RELOAD rejected")
            return False
        return True

    active = [entry for entry in active if apply(entry)]
    if not active:
        return 2
    stop, request = Event(), Event()

    def reload_loop():
        while not stop.is_set():
            request.wait()
            request.clear()
            if not stop.is_set():
                for entry in active:
                    apply(entry)

    signal.signal(signal.SIGHUP, lambda *_: request.set())
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    reload_thread = Thread(target=reload_loop, daemon=True)
    feed_thread = Thread(target=client.run, args=(stop, active[0][2]), kwargs={"symbols": ("METIS-USDT",)}, daemon=True)
    reload_thread.start()
    feed_thread.start()
    try:
        run_workers([worker for worker, _, _ in active], stop)
    finally:
        stop.set()
        request.set()
        reload_thread.join()
        feed_thread.join()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
