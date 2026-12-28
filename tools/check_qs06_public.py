"""Explicit public-only preflight; never arm, submit, read private data or certify."""
import argparse
from decimal import Decimal
import json

from dex.quickswap.client import QuickSwap
from kucoin.client import KuCoin, FeePolicy, bounded_side, number
from kucoin.config import Settings
from network_read import read_budget


def inspect(dex, market, metis_amount):
    out={}
    try:
        with read_budget(30):
            q=dex.quote()
            dex._check(q)
        out["polygon"]={"status":"observed","block":q.block,"block_hash":q.anchor,
                        "amount_atoms":q.amount,
                        "buy_quote_atoms":q.buy,"sell_quote_atoms":q.sell,
                        "reserve_base_atoms":q.reserve_base,"reserve_quote_atoms":q.reserve_quote}
    except Exception:
        out["polygon"]={"status":"unavailable"}
    for symbol,amount in (("METIS-USDT",metis_amount),("ORBS-USDT",Decimal(10000))):
        try:
            with read_budget(15):
                meta=market.symbol(symbol,refresh=True)
                book=market.snapshot(symbol,refresh=True)
                buy,sell=(bounded_side(book,meta,side,amount,FeePolicy("quote"),market.settings,market.clock)
                          for side in ("buy","sell"))
            out[symbol]={"status":"observed","amount":str(amount),"exchange_ms":book.exchange_ms,
                         "base_step":str(meta.base_step),"quote_step":str(meta.quote_step),
                         "price_step":str(meta.price_step),"min_funds":str(meta.min_funds),
                         "buy_limit":str(buy[1]),"sell_limit":str(sell[1])}
        except Exception:
            out[symbol]={"status":"unavailable"}
    return out


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--metis-amount",required=True)
    args=parser.parse_args()
    try:
        amount=number(args.metis_amount)
    except Exception:
        parser.error("Positive decimal METIS amount required")
    # Explicit fee-free public market geometry, not an account fee estimate.
    result=inspect(QuickSwap(),KuCoin(Settings(fee=Decimal(0),freshness=15)),amount)
    print(json.dumps({"scope":"public observation only; no account fee, no token-behavior or Normal clearance",
                      "results":result},sort_keys=True,indent=2))
    return 0 if all(value["status"]=="observed" for value in result.values()) else 1


if __name__=="__main__":
    raise SystemExit(main())
