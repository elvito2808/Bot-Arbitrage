"""Shared fixed-volume comparison against a separately supplied venue quote."""

from dataclasses import dataclass
from decimal import Decimal
from math import isfinite

from .config import USDC_SCALE
from .rpc import RpcError


@dataclass(frozen=True)
class MarketQuote:
    """Full-volume venue totals in USDT. Fees are separate from totals."""

    hbar_units: int
    buy_total: Decimal
    sell_total: Decimal
    buy_fee: Decimal
    sell_fee: Decimal
    expires: float


@dataclass(frozen=True)
class Opportunity:
    side: str
    hbar_units: int
    dex_limit: Decimal
    network_cost: Decimal
    profit: Decimal
    expires: float


def compare(quote, swap, market, fee_tinybars, now):
    if (not isinstance(market, MarketQuote) or market.hbar_units != quote.hbar_units
            or not isfinite(market.expires) or now >= min(quote.expires, market.expires)):
        raise RpcError("matching fresh full-volume market quote is unavailable")
    amounts = (market.buy_total, market.sell_total, market.buy_fee, market.sell_fee)
    if any(not isinstance(value, Decimal) or not value.is_finite() or value < 0 for value in amounts):
        raise RpcError("invalid market totals or fees")
    if min(market.buy_total, market.sell_total) <= 0 or market.sell_fee >= market.sell_total:
        raise RpcError("invalid market execution totals")
    limit = Decimal(swap.usdc_limit) / USDC_SCALE
    fees = quote.liquidity.usdc_fee(fee_tinybars)
    if swap.side == "BUY":
        profit = market.sell_total - market.sell_fee - limit - fees
    else:
        profit = limit - market.buy_total - market.buy_fee - fees
    return Opportunity(swap.side, quote.hbar_units, limit, fees, profit, min(quote.expires, market.expires))
