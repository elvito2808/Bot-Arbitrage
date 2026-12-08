"""Owner-only read-only NetSwap diagnostic after all development stages."""

import argparse
import os

from dotenv import load_dotenv

from dex.netswap import NetSwap
from dex.saucerswap.rpc import ReadOnlyRpc, RpcError
from main_bot import _ipv4_options, _metis_worker
from logging_utils import worker_logging
from network_read import read_budget


def main():
    parser = argparse.ArgumentParser(description="Read-only NetSwap VPS diagnostic")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--rpc-only", action="store_true", help="check chain ID without wallet or market reads")
    modes.add_argument("--transaction", help="read the canonical finalized record for an existing transaction")
    parser.add_argument("--trace-rpc", action="store_true", help="show sanitized RPC network phase timings")
    args = parser.parse_args()
    load_dotenv()
    log, _ = worker_logging("METIS", level="DEBUG", chain_id=1088)
    try:
        if args.rpc_only:
            log.info("Checking Metis chain ID")
            rpc = ReadOnlyRpc(os.getenv("METIS_RPC_URL", ""), trace_logger=log if args.trace_rpc else None,
                              **_ipv4_options("METIS_RPC_IPV4"))
            NetSwap(rpc, None, logger=log).connect()
            return 0
        worker = _metis_worker(log, trace_logger=log) if args.trace_rpc else _metis_worker(log)
        if args.transaction:
            with read_budget(5):
                record = worker.dex.finalized_transaction(args.transaction)
            if record is None:
                log.warning("Metis receipt missing or not finalized")
                return 1
            log.info("Finalized %s success=%s nonce=%d fee_wei=%d separate_l1_fee_wei=%s",
                     record.transaction_hash, record.succeeded, record.nonce, record.network_fee,
                     record.separate_l1_fee)
            return 0
        log.info("Checking Metis chain ID")
        worker.dex.connect()
        estimates_complete = True
        log.info("Reading Metis wallet balance and allowance")
        try:
            with read_budget(5):
                balances = worker.dex.balances(worker.wallet)
            log.info("Metis wallet native_wei=%d stable_atomic=%d allowance_atomic=%d",
                     balances.native, balances.stable, balances.allowance)
        except RpcError as error:
            log.error("Metis wallet read unavailable: %s", error)
            estimates_complete = False
        for side in ("BUY", "SELL"):
            log.info("%s checking route, quote and network fee", side)
            try:
                with read_budget(worker.dex.settings.quote_validity):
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
