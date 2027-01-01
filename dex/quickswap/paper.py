"""QuickSwap paper leg with explicit conservative POL expense assumption."""
from decimal import Decimal
from time import monotonic

from arbitrage import Evidence, Leg, _fresh
from execution_model import FeeValue
from rpc import RpcError
from .config import PAIR
from .execution import Settings
from owner_pricing import QUICKSWAP_NETWORK_USDT


def paper_leg(dex,settings,valuation,quote,side,*,clock=monotonic,owner_fixed=False):
    if (dex.pair!=PAIR or not isinstance(settings,Settings) or quote.amount!=PAIR.amount
            or side not in ("buy","sell")
            or type(owner_fixed) is not bool
            or (valuation is not None if owner_fixed else (not isinstance(valuation,FeeValue)
                or valuation.asset!="POL" or not _fresh(valuation.observed,valuation.expires,clock())))):
        raise RpcError("explicit paper POL fee cap and valuation required")
    # The managed observation already checked its block. Like NetSwap paper,
    # use a local freshness check without a second RPC for each direction.
    dex._require_fresh(quote)
    buy=side=="buy"
    volume=Decimal(quote.amount)/10**PAIR.base_decimals
    gross=Decimal(quote.buy if buy else quote.sell)/10**PAIR.quote_decimals
    atoms=quote.buy*(10000+settings.slippage_bps)//10000 if buy else (
        quote.sell*(10000-settings.slippage_bps)+9999)//10000
    limit=Decimal(atoms)/10**PAIR.quote_decimals
    fee=Decimal(settings.fee_cap)/10**18
    cost=QUICKSWAP_NETWORK_USDT if owner_fixed else fee*valuation.maximum_rate
    now=clock()
    expires=now+quote.expires-dex.clock()
    if valuation:expires=min(expires,valuation.expires)
    return Leg("QuickSwap","ORBS","USDC.e",side,volume,volume,gross,limit,cost,cost,None,None,
               (("POL",fee+Decimal(settings.reserve)/10**18),("USDC.e",limit) if buy else ("ORBS",volume)),
               "QuickSwap V2 reserves",now,expires,Evidence.INDICATIVE,
               notes=("paper POL fee cap, not actual gas",)+(
                   ("owner-fixed network cost 0.004471 USDT; not actual gas valuation",) if owner_fixed else ()),embedded=("pool fee and price impact",),
               source_timestamp=quote.anchor,bound_available=False,asset_costs=(("POL",fee),))
