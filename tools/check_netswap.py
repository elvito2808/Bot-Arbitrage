"""Owner-only read-only NetSwap diagnostic after all development stages."""

import argparse

from dotenv import load_dotenv

from dex.saucerswap.rpc import RpcError
from main_bot import _metis_worker
from logging_utils import worker_logging


def main():
    parser = argparse.ArgumentParser(description="Read-only NetSwap VPS diagnostic")
    parser.add_argument("--transaction", help="read the canonical finalized record for an existing transaction")
    args = parser.parse_args()
    load_dotenv()
    log, _ = worker_logging("METIS", level="DEBUG", chain_id=1088)
    try:
        worker = _metis_worker(log)
        if args.transaction:
            record = worker.dex.finalized_transaction(args.transaction)
            if record is None:
                log.warning("Metis receipt missing or not finalized")
                return 1
            log.info("Finalized %s success=%s nonce=%d fee_wei=%d separate_l1_fee_wei=%s",
                     record.transaction_hash, record.succeeded, record.nonce, record.network_fee,
                     record.separate_l1_fee)
            return 0
        worker.dex.connect()
        worker.dex.balances(worker.wallet)
        estimates_complete = True
        for side in ("BUY", "SELL"):
            try:
                quote = worker.dex.observe_market()
                intent = worker.dex.prepare(side, quote, worker.wallet)
                confirmed, pending = worker.dex.observe_nonce(worker.wallet, quote)
                if confirmed != pending:
                    raise RpcError("pending transaction prevents a stable nonce estimate")
                total, l1 = worker.dex.estimate_network_fee(intent, quote, worker.wallet, confirmed)
                log.info("%s swap total_estimate_wei=%d separate_l1_estimate_wei=%s", side, total, l1)
            except RpcError as error:
                log.error("%s swap fee estimate unavailable: %s", side, error)
                estimates_complete = False
    except RpcError as error:
        log.error("METIS diagnostic incomplete: %s", error)
        return 1
    except (OSError, ValueError, KeyError, TypeError):
        log.error("METIS diagnostic incomplete; verify deployment evidence and read-only settings")
        return 1
    log.info("Read-only diagnostics finished; fee bounds require separate evidence")
    return 0 if estimates_complete else 1


if __name__ == "__main__":
    raise SystemExit(main())
