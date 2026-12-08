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
from dex.saucerswap.mirror import PublicMirror
from dex.saucerswap.rpc import ReadOnlyRpc, RpcError
from logging_utils import worker_logging


def main():
    parser = argparse.ArgumentParser(description="Read-only SaucerSwap V1 VPS diagnostic")
    parser.add_argument("--amount", type=Decimal, default=Decimal("10000"))
    parser.add_argument("--verified-pool-alias", type=address)
    parser.add_argument("--deployment-evidence", type=Path)
    parser.add_argument("--debug", action="store_true")
    parser.add_argument("--transaction", help="read an existing root consensus transaction")
    args = parser.parse_args()
    load_dotenv()
    log, _ = worker_logging("HBAR", level="DEBUG" if args.debug else "INFO")
    try:
        mirror = PublicMirror()
        if args.transaction:
            fingerprint, stamp, outcome, fee = mirror.consensus_transaction(args.transaction)
            log.info("Hedera record hash=%s consensus=%s result=%s fee_tinybars=%d",
                     fingerprint, stamp, outcome, fee)
            return 0
        rpc = ReadOnlyRpc(os.getenv("HEDERA_RPC_URL", ""))
        wallet = address(os.getenv("HEDERA_ACCOUNT_ADDRESS", ""))
        evidence = (DeploymentEvidence.from_document(json.loads(args.deployment_evidence.read_text()))
                    if args.deployment_evidence else None)
        alias = args.verified_pool_alias or os.getenv("HEDERA_VERIFIED_POOL_ALIAS")
        if evidence and alias and address(alias) != address(evidence.pool.evm_address):
            raise ValueError("pool alias conflicts with deployment evidence")
        dex = SaucerSwap(rpc, Settings(amount=args.amount), logger=log, mirror=mirror,
                         verified_pool_alias=evidence.pool.evm_address if evidence else alias)
        dex.connect()
        log.info("Public wallet %s", wallet)
        log.info("Quote cycle started")
        quote = dex.quote()
        if evidence:
            evidence.check(dex, quote.block)
            dex.require_canonical(quote)
            log.info("Router, Factory and pool runtime hashes match the supplied independent records")
        else:
            try:
                mirror.deployment_evidence(dex, quote.block)
                log.info("Router, Factory and pool runtime hashes match the public Mirror Node")
            except RpcError:
                log.warning("Independent Mirror Node runtime corroboration unavailable")
        balances = dex.balances(wallet, quote.block)
        log.info("Wallet balances %s HBAR / %s USDC",
                 Decimal(balances.hbar_units) / HBAR_SCALE,
                 Decimal(balances.usdc_units) / USDC_SCALE)
        log.debug("USDC allowance atomic=%d", balances.usdc_allowance)
        log.info("Total buy %s USDC, total sell %s USDC", quote.buy_total, quote.sell_total)
        complete = True
        for side in ("BUY", "SELL"):
            try:
                fresh = dex.quote()
                dex.estimate_relay_fee(dex.prepare(side, fresh, wallet), fresh)
            except RpcError as error:
                log.error("%s fee estimate unavailable: %s", side, error)
                complete = False
        try:
            log.info("USDC wallet relationship=%s", mirror.relationship(wallet, dex.deployment.usdc))
        except RpcError as error:
            log.warning("%s", error)
            complete = False
        for token in (dex.deployment.usdc, dex.deployment.whbar):
            try:
                present = mirror.token_fee_schedule_present(token)
                log.info("Hedera token %s public custom-fee entries present=%s", token, present)
            except RpcError as error:
                log.warning("Hedera token %s: %s", token, error)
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
