"""Verified account fee policy and exact-net Classic FOK settlement."""

from dataclasses import dataclass, replace
from decimal import Decimal
import re
from uuid import uuid4

import notify_events as notify
import telemetry_writer as telemetry
from arbitrage import _fresh, _money
from balance_manager import Requirement, Resource
from execution_model import Actual, FeeValue, Plan, PreparedAction, ZERO

from .client import FeePolicy, bounded_side, number, rounded
from .config import SYMBOLS
from .orders import settle
from .transport import Unavailable


@dataclass(frozen=True)
class AccountFees:
    account: str
    symbol: str
    side: str
    policy: FeePolicy
    rate: Decimal
    received: float
    expires: float
    ceiling_rounding: bool
    tax_free: bool
    discount_accounted: bool
    independently_verified: bool
    kcs_valuation: FeeValue | None = None


class KuCoinExecution:
    name = "KuCoin"

    def __init__(self, client, port, account, symbol, fees, *, rate_reader=None, allow_orbs=False, owner_fixed=False):
        self.rate_reader = rate_reader
        if (not isinstance(account, str) or not re.fullmatch(r"[1-9][0-9]*", account)
                or (symbol not in SYMBOLS and not (allow_orbs is True and symbol == "ORBS-USDT" and (callable(fees) or (owner_fixed is True and fees is None))))):
            raise ValueError("verified canonical KuCoin UID and symbol required")
        self.client, self.port, self.account, self.symbol, self.fees = client, port, account, symbol, fees
        self.base = self._resource(symbol.split("-")[0])
        self.stable = self._resource("USDT")
        self.kcs = self._resource("KCS")

    def _resource(self, asset):
        return Resource(self.name, self.account, "CLASSIC-SPOT", asset)

    def available(self):
        return {self._resource(asset): balance.available
                for asset, balance in self.client.balances(refresh=True).items()}

    def plan(self, side, net):
        client = self.client
        fixed = self.fees is None and self.symbol == "METIS-USDT"
        if fixed:
            policy, rate, valuation = FeePolicy("quote"), Decimal("0.001"), None
        else:
            evidence = self.fees(self.symbol, side)
            if (not isinstance(evidence, AccountFees) or evidence.account != self.account
                    or evidence.symbol != self.symbol or evidence.side != side
                    or not _fresh(evidence.received, evidence.expires, client.clock())
                    or not all(flag is True for flag in (evidence.ceiling_rounding, evidence.tax_free,
                                                         evidence.discount_accounted, evidence.independently_verified))
                    or not _money(evidence.rate) or evidence.rate >= 1
                    or evidence.rate != (self.rate_reader(self.symbol, side) if self.rate_reader else client.settings.fee)
                    or not isinstance(evidence.policy, FeePolicy)):
                raise Unavailable("verified Classic account fee policy unavailable")
            policy, rate, valuation = evidence.policy, evidence.rate, evidence.kcs_valuation
        if policy.currency == "KCS" and side == "sell":
            raise Unavailable("unbounded KCS fee on a FOK sell")
        if policy.currency == "KCS" and (not isinstance(valuation, FeeValue)
                or valuation.asset != "KCS" or valuation.quality != "exact"
                or valuation.maximum_rate != policy.kcs_price or valuation.exact_rate != policy.kcs_price
                or not _fresh(valuation.observed, valuation.expires, client.clock())):
            raise Unavailable("independently evidenced KCS fee valuation unavailable")
        book = notify.observed("KuCoin", client.snapshot, self.symbol)
        meta = client.symbol(self.symbol)
        quote, limit, gross, fee_bound, kcs = bounded_side(book, meta, side, net, policy, replace(client.settings, fee=rate), client.clock)
        if fixed: telemetry.cex_quote(side,net,quote,book)
        buy = side == "buy"
        if fixed:
            fee_bound = rounded(gross * rate, meta.quote_step)
        requirements = [Requirement(self.stable, gross, fee_bound if policy.currency == "quote" else ZERO, ZERO)
                        if buy else Requirement(self.base, quote.net_size, ZERO, ZERO)]
        if kcs:
            requirements.append(Requirement(self.kcs, ZERO, kcs, ZERO))
        expiry = quote.expires if fixed else min(evidence.expires, quote.expires, valuation.expires if valuation else quote.expires)

        def current():
            return client.clock() < expiry and client.snapshot(self.symbol) is book

        def prepare():
            client_oid = uuid4().hex
            payload = {"clientOid": client_oid, "symbol": self.symbol, "side": side, "type": "limit",
                       "timeInForce": "FOK", "price": format(limit, "f"), "size": format(quote.gross_size, "f")}
            proof = {"payload": payload, "net": str(net), "fee_currency": quote.fee_currency,
                     "maximum_quote": str(gross + fee_bound if buy else ZERO),
                     "minimum_quote": str(gross - fee_bound if not buy else ZERO),
                     "kcs_price": str(policy.kcs_price) if policy.currency == "KCS" else None, "account": self.account,
                     "valuation": valuation.record() if valuation else None,
                     "tax_free": True, "owner_fixed": fixed, "rate": str(rate), "increment": str(meta.quote_step if policy.currency == "quote"
                                                                  else policy.increment)}
            return PreparedAction(client_oid, proof, lambda: self.port.submit(payload.copy()))

        affected = (self.base, self.stable, self.kcs) if kcs else (self.base, self.stable)
        return Plan("fok", net, (-gross if buy else gross) - fee_bound, tuple(requirements), expiry, current, prepare,
                    affected, display_price=quote.gross / net if fixed else None)

    def reconcile(self, identity, proof, timeout):
        payload = proof["payload"]
        if (proof["account"] != self.account or payload["symbol"] != self.symbol
                or payload["clientOid"] != identity):
            return None
        start = self.client.clock()
        row = self.port.lookup(self.symbol, identity, timeout)
        if (not isinstance(row, dict) or row.get("active") is not False
                or not all(row.get(key) == payload[key] for key in ("clientOid", "symbol", "side", "type", "timeInForce"))
                or number(row.get("size")) != Decimal(payload["size"]) or number(row.get("price")) != Decimal(payload["price"])
                or not isinstance(row.get("id"), str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", row["id"])):
            return None
        left = timeout - (self.client.clock() - start)
        if left <= 0:
            return None
        fills, complete = self.port.fills(self.symbol, row["id"], left)
        if complete is not True or self.client.clock() - start >= timeout:
            return None
        outcome = settle(row, fills, proof, allow_terminal_partial=True)
        if outcome.status not in {"FULL_FILL", "ZERO_FILL", "TERMINAL_PARTIAL"}:
            return None
        fee_currency = proof["fee_currency"]
        fees = dict(outcome.fees)
        buy = payload["side"] == "buy"
        value = Decimal(proof["kcs_price"]) if proof["kcs_price"] else ZERO
        if outcome.size and not proof.get("owner_fixed"):
            # The installed policy must match aggregate rounding. Unsupported
            # fill-by-fill rounding or a changed tax/discount stays unresolved.
            basis = outcome.size if fee_currency == self.base.asset else outcome.funds
            if fee_currency == "KCS":
                basis /= value
            expected = rounded(basis * Decimal(proof["rate"]), Decimal(proof["increment"]))
            if fees.get(fee_currency) != expected:
                return None
        base_fee, stable_fee, kcs = (fees.get(key.asset, ZERO) for key in (self.base, self.stable, self.kcs))
        net = outcome.size + (-base_fee if buy else base_fee)
        cash = (-outcome.funds if buy else outcome.funds) - stable_fee
        debits = [(self.stable, -cash)] if buy else [(self.base, net)]
        if kcs:
            debits.append((self.kcs, kcs))
        status = {"FULL_FILL": "success", "ZERO_FILL": "failed", "TERMINAL_PARTIAL": "partial"}[outcome.status]
        credits = ((self.base, net),) if buy and net else ((self.stable, cash),) if not buy and cash else ()
        return Actual(status, net, cash, kcs * value, tuple(debits), outcome.fees, row["id"], credits,
                      FeeValue.read(proof["valuation"]) if proof["valuation"] else None)
