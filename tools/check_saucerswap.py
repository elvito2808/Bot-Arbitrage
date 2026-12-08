"""Owner-only VPS diagnostic. Run as python -m tools.check_saucerswap."""

import argparse
from decimal import Decimal
import os

from dotenv import load_dotenv

from dex.saucerswap import SaucerSwap, Settings
from dex.saucerswap.config import HBAR_SCALE, USDC_SCALE, address
from dex.saucerswap.rpc import ReadOnlyRpc, RpcError
from logging_utils import worker_logging


def main():
    parser = argparse.ArgumentParser(description="Read-only SaucerSwap V1 VPS diagnostic")
    parser.add_argument("--amount", type=Decimal, default=Decimal("10000"))
    parser.add_argument("--verified-pool-alias", type=address)
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()
    load_dotenv()
    log, _ = worker_logging("HBAR", level="DEBUG" if args.debug else "INFO")
    try:
        rpc = ReadOnlyRpc(os.getenv("HEDERA_RPC_URL", ""))
        wallet = address(os.getenv("HEDERA_ACCOUNT_ADDRESS", ""))
        dex = SaucerSwap(rpc, Settings(amount=args.amount), logger=log,
                         verified_pool_alias=args.verified_pool_alias)
        dex.connect()
        log.info("Public wallet %s", wallet)
        log.info("Quote cycle started")
        quote = dex.quote()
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
        log.info("Quote cycle finished")
        return 0 if complete else 1
    except (ValueError, RpcError) as error:
        log.error("%s", error)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
