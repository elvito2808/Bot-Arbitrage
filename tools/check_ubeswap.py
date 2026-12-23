"""Owner-run read-only Celo Ubeswap V2 quote check."""

from decimal import Decimal, localcontext
import sys

from dex.ubeswap.client import Ubeswap
from dex.ubeswap.config import CHAIN_ID, PAIR
from rpc import RpcError


def units(value, decimals):
    with localcontext() as context:
        context.prec = max(50, len(str(value)) + decimals + 1)
        return Decimal(value) / Decimal(10**decimals)


def main():
    try:
        quote = Ubeswap().quote()
    except (RpcError, ValueError, OSError, TypeError, KeyError) as error:
        reason = str(error) if isinstance(error, (RpcError, ValueError)) else type(error).__name__
        print(f"Ubeswap check failed ({reason}). No quote available.", file=sys.stderr)
        return 1

    base_scale, quote_scale = quote.base_decimals, quote.quote_decimals
    print(f"Celo Mainnet connected (chain {CHAIN_ID}) | block {quote.block} {quote.anchor}")
    print(f"Ubeswap V2 pool {PAIR.pool}")
    print("Code presence, CREATE2, Router, Factory, pair, token order and Router quotes checked.")
    print("Contract source/runtime matching and token transfer behavior remain unverified.")
    print(f"On-chain decimals: {PAIR.base_symbol}={base_scale}, {PAIR.quote_symbol}={quote_scale}")
    print(f"Liquidity OK | {units(quote.reserve_base, base_scale):f} {PAIR.base_symbol} | "
          f"{units(quote.reserve_quote, quote_scale):f} {PAIR.quote_symbol}")
    print("Both reserve-derived amounts match the Router at the same block.")
    print("mcUSD is a Moola interest-bearing token; USD parity is not verified.")
    print("Published pool fee 0.30% included. CELO network fee excluded.")
    print(f"BUY  {PAIR.amount:f} {PAIR.base_symbol} costs "
          f"{units(quote.buy, quote_scale):f} {PAIR.quote_symbol} "
          f"({quote.buy_price:f} {PAIR.quote_symbol}/{PAIR.base_symbol})")
    print(f"SELL {PAIR.amount:f} {PAIR.base_symbol} yields "
          f"{units(quote.sell, quote_scale):f} {PAIR.quote_symbol} "
          f"({quote.sell_price:f} {PAIR.quote_symbol}/{PAIR.base_symbol})")
    print(f"Quote time {quote.timestamp} | expires {quote.expires} (Unix seconds)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
