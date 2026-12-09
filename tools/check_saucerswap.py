"""Owner-only VPS diagnostic. Run as python -m tools.check_saucerswap."""

import argparse
from decimal import Decimal
import json
import os
from pathlib import Path

from dotenv import load_dotenv

from dex.saucerswap import SaucerSwap, Settings
from dex.saucerswap.config import HBAR_SCALE, USDC_SCALE, address
from dex.saucerswap.evidence import DeploymentEvidence
from config import rpc_endpoint
from dex.saucerswap.rpc import ReadOnlyRpc, RpcError
from logging_utils import worker_logging
from network_read import read_budget


def main():
    parser = argparse.ArgumentParser(description="Read-only SaucerSwap V1 VPS diagnostic")
    parser.add_argument("--amount", type=Decimal, default=Decimal("10000"))
    parser.add_argument("--deployment-evidence", type=Path)
    parser.add_argument("--debug", action="store_true")
    parser.add_argument("--rpc-only", action="store_true", help="check chain ID without wallet or market reads")
    parser.add_argument("--trace-rpc", action="store_true", help="show sanitized RPC network phase timings")
    args = parser.parse_args()
    load_dotenv()
    log, _ = worker_logging("HBAR", level="DEBUG" if args.debug else "INFO")
    try:
        rpc = ReadOnlyRpc(rpc_endpoint("hedera"), trace_logger=log if args.trace_rpc else None)
        if args.rpc_only:
            log.info("Checking Hedera chain ID")
            SaucerSwap(rpc, logger=log).connect()
            return 0
        wallet = address(os.getenv("HEDERA_ACCOUNT_ADDRESS", ""))
        evidence = (DeploymentEvidence.from_document(json.loads(args.deployment_evidence.read_text()))
                    if args.deployment_evidence else None)
        dex = SaucerSwap(rpc, Settings(amount=args.amount), logger=log)
        log.info("Checking Hedera chain ID")
        dex.connect()
        log.info("Public wallet %s", wallet)
        log.info("Quote cycle started")
        with read_budget(dex.settings.quote_validity):
            quote = dex.quote()
        if evidence:
            with read_budget(5):
                evidence.check(dex, quote.block)
                dex.require_canonical(quote)
            log.info("Router, Factory and pool runtime hashes match the supplied independent records")
        log.info("Reading Hedera wallet balance and allowance")
        with read_budget(5):
            balances = dex.balances(wallet, quote.block)
        log.info("Wallet balances %s HBAR / %s USDC",
                 Decimal(balances.hbar_units) / HBAR_SCALE,
                 Decimal(balances.usdc_units) / USDC_SCALE)
        log.debug("USDC allowance atomic=%d", balances.usdc_allowance)
        log.info("Total buy %s USDC, total sell %s USDC", quote.buy_total, quote.sell_total)
        hts = dex.observe_hts(wallet, quote.block)
        complete = all(item is not None for item in (hts.usdc_associated, hts.usdc_fees, hts.whbar_fees))
        for side in ("BUY", "SELL"):
            try:
                with read_budget(dex.settings.quote_validity):
                    fresh = dex.quote()
                    dex.estimate_relay_fee(dex.prepare(side, fresh, wallet), fresh)
            except RpcError as error:
                log.error("%s fee estimate unavailable: %s", side, error)
                complete = False
        log.info("Quote cycle finished")
        return 0 if complete else 1
    except (OSError, json.JSONDecodeError):
        log.error("Deployment evidence file could not be read")
        return 1
    except (ValueError, RpcError) as error:
        log.error("%s", error)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
