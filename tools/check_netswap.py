"""Owner-only read-only NetSwap diagnostic after all development stages."""

import argparse
from pathlib import Path
from metis_paper_gas import PaperGas
from dex.netswap.config import M_USDC

from dotenv import load_dotenv

from dex.netswap import NetSwap
from dex.saucerswap.rpc import ReadOnlyRpc, RpcError
from config import rpc_endpoint
from main_bot import _metis_worker
from logging_utils import worker_logging
from network_read import read_budget


def main():
    parser = argparse.ArgumentParser(description="Read-only NetSwap VPS diagnostic")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--rpc-only", action="store_true", help="check chain ID without wallet or market reads")
    modes.add_argument("--transaction", help="read the canonical finalized record for an existing transaction")
    parser.add_argument("--trace-rpc", action="store_true", help="show sanitized RPC network phase timings")
    parser.add_argument("--log-dir", type=Path, default=Path("logs"))
    parser.add_argument("--paper-gas", type=Path, default=Path("/etc/metis-bot/paper-gas.json"))
    args = parser.parse_args()
    load_dotenv()
    log, _ = worker_logging("METIS", level="DEBUG", chain_id=1088, directory=args.log_dir)
    try:
        if args.rpc_only:
            log.info("Checking Metis chain ID")
            rpc = ReadOnlyRpc(rpc_endpoint("metis"), trace_logger=log if args.trace_rpc else None)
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
        gas = PaperGas(args.paper_gas)
        secondary = NetSwap(worker.dex.rpc, worker.dex.deployment, worker.dex.settings, stable_token=M_USDC)
        for stable, dex in (("m.USDT", worker.dex), ("m.USDC", secondary)):
            for side in ("BUY", "SELL"):
                try:
                    with read_budget(dex.settings.quote_validity):
                        quote = dex.observe_market()
                        intent = dex.prepare(side, quote, worker.wallet)
                        total, source, expires = gas.estimate(dex, quote, intent, worker.wallet)
                    log.info("%s %s amount=%s buy=%s sell=%s fee_wei=%s provenance=%s ttl_remaining=%s",
                             stable, side, dex.settings.amount, quote.buy_price, quote.sell_price, total,
                             source, expires - dex.clock())
                except (RpcError, OSError, ValueError, KeyError) as error:
                    log.error("%s %s diagnostic incomplete (%s)", stable, side, type(error).__name__)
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
