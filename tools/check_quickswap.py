"""Owner-run Polygon QuickSwap V2 price check. No wallet or exchange access."""
from decimal import Decimal
import sys

from dex.quickswap.client import QuickSwap
from dex.quickswap.config import CHAIN_ID, PAIR
from rpc import RpcError


def main():
    try:
        q = QuickSwap().quote()
    except (RpcError, ValueError, OSError, TypeError, KeyError) as error:
        reason = str(error) if isinstance(error, (RpcError, ValueError)) else type(error).__name__
        print(f"QuickSwap check failed ({reason}). No quote available.", file=sys.stderr)
        return 1

    base = Decimal(10**PAIR.base_decimals)
    quote = Decimal(10**PAIR.quote_decimals)
    print(f"Polygon PoS connected (chain {CHAIN_ID}) | block {q.block} {q.anchor}")
    print(f"QuickSwap V2 pool {PAIR.pool}")
    print("Contract checks passed for code presence, Router, Factory, pair, tokens and decimals.")
    print("Deployed source, proxy identity and transfer behavior remain unverified.")
    print(f"Liquidity OK | {q.reserve_base / base:f} ORBS | {q.reserve_quote / quote:.6f} USDC.e")
    print("Both Router quotes match. Pool fee 0.30% included. POL network fee excluded.")
    print(f"BUY  {q.amount / base:f} ORBS costs {q.buy / quote:.6f} USDC.e ({q.buy_price:f} USDC.e/ORBS)")
    print(f"SELL {q.amount / base:f} ORBS yields {q.sell / quote:.6f} USDC.e ({q.sell_price:f} USDC.e/ORBS)")
    print(f"Quote time {q.timestamp} | expires {q.expires} (Unix seconds)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
