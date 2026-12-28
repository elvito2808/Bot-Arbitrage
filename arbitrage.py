"""Venue-neutral, read-only evaluation of two exact-net-volume legs."""

from dataclasses import dataclass
from decimal import Decimal, localcontext
from enum import StrEnum
from math import isfinite
from typing import Mapping

STABLES = frozenset({"USDC", "USDT", "m.USDT", "m.USDC", "USDC.e"})
ZERO = Decimal(0)


class Evidence(StrEnum):
    VERIFIED = "verified"
    INDICATIVE = "indicative"
    PARTIAL = "partial"


@dataclass(frozen=True)
class Leg:
    venue: str
    base: str
    stable: str
    side: str
    target: Decimal
    gross_base: Decimal
    gross: Decimal
    limit: Decimal
    observed_cost: Decimal
    bounded_cost: Decimal
    fee_currency: str | None
    fee_amount: Decimal | None
    required: tuple[tuple[str, Decimal], ...]
    source: str
    received: float
    expires: float
    evidence: Evidence
    notes: tuple[str, ...] = ()
    embedded: tuple[str, ...] = ()
    funding_unknown: tuple[str, ...] = ()
    funding_blocks: tuple[str, ...] = ()
    source_timestamp: str | int | None = None
    bound_available: bool = True
    asset_costs: tuple[tuple[str, Decimal], ...] | None = None


@dataclass(frozen=True)
class BalanceSnapshot:
    available: Mapping[str, Decimal]
    received: float
    expires: float


@dataclass(frozen=True)
class Result:
    status: str
    subtotal: Decimal | None
    bounded_subtotal: Decimal | None
    profit: Decimal | None
    bounded_profit: Decimal | None
    above_threshold: bool | None
    funding: str
    reasons: tuple[str, ...]
    expires: float | None = None
    evidence: Evidence | None = None
    estimated_profit: Decimal | None = None
    estimated_above_threshold: bool | None = None


def _money(value, *, positive=False):
    return isinstance(value, Decimal) and value.is_finite() and (value > 0 if positive else value >= 0)


def _fresh(received, expires, now):
    return (type(received) in (int, float) and type(expires) in (int, float)
            and isfinite(received) and isfinite(expires) and received <= now < expires)


def _valid(leg, side, now):
    return (isinstance(leg, Leg) and leg.side == side and leg.stable in STABLES
            and bool(leg.base) and bool(leg.venue) and isinstance(leg.evidence, Evidence)
            and _fresh(leg.received, leg.expires, now)
            and all(_money(value, positive=True) for value in (leg.target, leg.gross_base, leg.gross, leg.limit))
            and all(_money(value) for value in (leg.observed_cost, leg.bounded_cost))
            and (leg.fee_amount is None or _money(leg.fee_amount))
            and all(asset and _money(amount) for asset, amount in leg.required)
            and (leg.limit >= leg.gross if side == "buy" else leg.limit <= leg.gross)
            and (leg.gross_base != leg.target
                 if leg.fee_currency == leg.base and leg.fee_amount
                 else leg.gross_base == leg.target)
            and (leg.fee_currency != leg.base or leg.fee_amount is None
                 or leg.gross_base + (-leg.fee_amount if side == "buy" else leg.fee_amount) == leg.target)
            and leg.gross >= leg.observed_cost and (side == "buy" or leg.limit >= leg.bounded_cost))


def _funding(legs, balances, now):
    unknown, short = [], []
    for leg in legs:
        unknown.extend(f"{leg.venue}: {reason}" for reason in leg.funding_unknown)
        short.extend(f"{leg.venue}: {reason}" for reason in leg.funding_blocks)
        frame = balances.get(leg.venue)
        if not isinstance(frame, BalanceSnapshot) or not _fresh(frame.received, frame.expires, now):
            unknown.append(f"{leg.venue}: available balance missing or expired")
            continue
        debits = {}
        for asset, amount in leg.required:
            debits[asset] = debits.get(asset, ZERO) + amount
        for asset, amount in debits.items():
            balance = frame.available.get(asset)
            if not _money(balance):
                unknown.append(f"{leg.venue}: {asset} available balance missing")
            elif balance < amount:
                short.append(f"{leg.venue}: insufficient {asset} (need {amount}, available {balance})")
    state = "insufficient" if short else "unknown" if unknown else "sufficient"
    return state, tuple(short + unknown)


def evaluate(buy, sell, balances, threshold, *, clock):
    """Return hypothetical economics and funding separately, with no execution status."""
    now = clock()
    if not _money(threshold):
        raise ValueError("invalid profit threshold")
    if (not _valid(buy, "buy", now) or not _valid(sell, "sell", now)
            or buy.base != sell.base or buy.target != sell.target or buy.venue == sell.venue):
        return Result("unknown", None, None, None, None, None, "unknown",
                      ("missing, stale, invalid or mismatched full-volume quote",))
    expiry = min(buy.expires, sell.expires)
    with localcontext() as precision:
        precision.prec = 100
        subtotal = sell.gross - buy.gross - buy.observed_cost - sell.observed_cost
        bound = (sell.limit - buy.limit - buy.bounded_cost - sell.bounded_cost
                 if buy.bound_available and sell.bound_available else None)
        funding, reasons = _funding((buy, sell), balances, now)
    notes = buy.notes + sell.notes + reasons
    if clock() >= expiry:
        return Result("unknown", None, None, None, None, None, "unknown",
                      ("quote expired during evaluation",))
    if Evidence.PARTIAL in (buy.evidence, sell.evidence):
        return Result("partial", subtotal, bound, None, None, None, funding, notes, expiry, Evidence.PARTIAL)
    evidence = (Evidence.INDICATIVE if Evidence.INDICATIVE in (buy.evidence, sell.evidence)
                else Evidence.VERIFIED)
    if bound is None:
        return Result("estimated", subtotal, None, None, None, None, funding, notes,
                      expiry, Evidence.INDICATIVE, subtotal, subtotal > threshold)
    above = bound > threshold
    if not above:
        status = "below_threshold"
    elif funding == "insufficient":
        status = "insufficient_funds"
    elif Evidence.INDICATIVE in (buy.evidence, sell.evidence) or funding != "sufficient":
        status = "indicative"
    else:
        status = "evidence_qualified_hypothetical"
    indicative = evidence == Evidence.INDICATIVE
    return Result(status, subtotal, bound, subtotal, bound, above, funding, notes, expiry, evidence,
                  subtotal if indicative else None, subtotal > threshold if indicative else None)


@dataclass(frozen=True)
class MarketQuote:
    """Full-volume venue totals in USDT. Fees are separate from totals."""

    base_units: int
    buy_total: Decimal
    sell_total: Decimal
    buy_fee: Decimal
    sell_fee: Decimal
    expires: float


@dataclass(frozen=True)
class Opportunity:
    side: str
    base_units: int
    dex_limit: Decimal
    network_cost: Decimal
    profit: Decimal
    expires: float
