"""Owner-only Classic Spot read diagnostic for the final VPS stage."""

import argparse

from dotenv import load_dotenv

from kucoin.client import KuCoin
from kucoin.config import SYMBOLS, Settings
from kucoin.transport import ClassicRest, Credentials, Unavailable
from kucoin.worker import QuoteWorker
from logging_utils import worker_logging


def main():
    parser = argparse.ArgumentParser(description="Read-only KuCoin Classic Spot depth and optional balances")
    parser.add_argument("--balances", action="store_true", help="read available and held Spot funds")
    args = parser.parse_args()
    load_dotenv()
    try:
        settings = Settings.from_env()
        rest = ClassicRest(settings, Credentials.from_env() if args.balances else None)
    except ValueError:
        print("Invalid KuCoin environment settings")
        return 2
    client = KuCoin(settings, rest)
    complete = True
    for symbol in SYMBOLS:
        log, _ = worker_logging(symbol.split("-")[0], level="DEBUG", chain_id="N/A")
        try:
            QuoteWorker(client, symbol, private_balances=args.balances, logger=log).tick()
        except Unavailable as error:
            log.error("KuCoin diagnostic incomplete: %s", error)
            complete = False
    return 0 if complete else 1


if __name__ == "__main__":
    raise SystemExit(main())
