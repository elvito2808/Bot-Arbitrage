"""Limit FOK preparation and reconciliation over an injected offline order port."""

from contextlib import closing
from dataclasses import dataclass
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR, localcontext
import json
import re
import sqlite3
from typing import Protocol

from .client import Book, number, price_side, rounded
from .transport import Unavailable


@dataclass(frozen=True)
class Fok:
    payload: dict
    net_size: Decimal
    maximum_quote: Decimal
    minimum_quote: Decimal
    expires: float
    fee_currency: str
    book: Book


def prepare(client, symbol, side, quantity, policy, client_oid, *, profit_check):
    if not isinstance(client_oid, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,40}", client_oid):
        raise Unavailable("invalid clientOid")
    meta = client.symbol(symbol)
    book = client.snapshot(symbol)
    first = price_side(book, meta, side, quantity, policy, client.settings.fee, client.clock())
    buy = side == "buy"
    with localcontext() as ctx:
        ctx.prec = 100
        slip = client.settings.slippage
        limit = rounded(first.worst * (1 + slip if buy else 1 - slip), meta.price_step,
                        ROUND_FLOOR if buy else ROUND_CEILING)
        selected = price_side(book, meta, side, quantity, policy, client.settings.fee, client.clock(), limit)
        bound = limit * selected.gross_size
        rate = client.settings.fee
        if policy.currency == "quote":
            fee_bound = rounded(bound * rate, meta.quote_step)
            if not buy and rate:
                # The round-up can jump as proceeds improve across a fee tick.
                fee_bound += meta.quote_step
        elif policy.currency == "KCS":
            fee_bound = rounded(max(bound, selected.gross) * rate / policy.kcs_price,
                                policy.increment) * policy.kcs_price
        else:
            fee_bound = Decimal(0)
        maximum = bound + fee_bound if buy else Decimal(0)
        minimum = bound - fee_bound if not buy else Decimal(0)
        if minimum < 0:
            raise Unavailable("invalid fee-adjusted FOK bound")
        if profit_check(side, maximum if buy else minimum, selected.expires) is not True:
            raise Unavailable("fresh FOK profit bounds unavailable")
        if client.clock() >= selected.expires or client.snapshot(symbol) is not book:
            raise Unavailable("FOK depth changed or expired during preflight")
        return Fok({"clientOid": client_oid, "symbol": symbol, "side": side, "type": "limit",
                    "timeInForce": "FOK", "price": format(limit, "f"),
                    "size": format(selected.gross_size, "f")}, selected.net_size,
                   maximum, minimum, selected.expires, selected.fee_currency, book)


class OrderPort(Protocol):
    def submit(self, order: dict) -> None: ...
    def lookup(self, symbol: str, client_oid: str, timeout: int) -> dict | None: ...
    def fills(self, symbol: str, order_id: str, timeout: float) -> tuple[list, bool]: ...


@dataclass(frozen=True)
class Outcome:
    status: str
    order_id: str | None = None
    size: Decimal | None = None
    funds: Decimal | None = None
    fees: tuple = ()


class Orders:
    """The shipped read-only client does not configure this execution port."""

    def __init__(self, path, client, port: OrderPort, *, authorize=None, logger=None, trades=None):
        self.path, self.client, self.port, self.authorize = path, client, port, authorize
        self.logger, self.trades = logger, trades
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS kucoin_orders (
                client_oid TEXT PRIMARY KEY, intent TEXT NOT NULL, state TEXT NOT NULL,
                order_id TEXT UNIQUE, outcome TEXT)""")
            db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS kucoin_unresolved
                ON kucoin_orders ((1)) WHERE state IN ('UNKNOWN', 'ANOMALOUS')""")

    def pending(self):
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute(
                "SELECT client_oid, intent, state, order_id FROM kucoin_orders "
                "WHERE state IN ('UNKNOWN', 'ANOMALOUS')"
            ).fetchone()

    def attempt(self, symbol, side, quantity, policy, client_oid, *, profit_check):
        if self.pending():
            return self.reconcile()
        if self.authorize is None or self.authorize() is not True:
            raise Unavailable("KuCoin Normal is disabled")
        # Refresh the available (unheld) balance before building the fresh plan.
        balances = self.client.balances(refresh=True)
        order = prepare(self.client, symbol, side, quantity, policy, client_oid, profit_check=profit_check)
        payload = order.payload
        currency, debit = ("USDT", order.maximum_quote) if side == "buy" else (symbol.split("-")[0], order.net_size)
        if currency not in balances or balances[currency].available < debit:
            raise Unavailable("insufficient available Classic Spot balance")
        if policy.currency == "KCS":
            price = Decimal(payload["price"])
            # A limit sell has no upper proceeds bound. Its KCS balance/fee cannot
            # be proven by the floor price, so it remains diagnostic-only.
            if side == "sell":
                raise Unavailable("KCS fee upper bound unavailable for FOK sell")
            with localcontext() as ctx:
                ctx.prec = 100
                kcs_debit = rounded(price * Decimal(payload["size"]) * self.client.settings.fee
                                    / policy.kcs_price, policy.increment)
            if "KCS" not in balances or balances["KCS"].available < kcs_debit:
                raise Unavailable("insufficient available KCS for fee")
        if (self.client.clock() >= order.expires or self.client.snapshot(symbol) is not order.book
                or self.authorize() is not True):
            raise Unavailable("FOK quote expired or authorization unavailable")
        intent = {"payload": payload, "net": str(order.net_size), "fee_currency": order.fee_currency,
                  "maximum_quote": str(order.maximum_quote), "minimum_quote": str(order.minimum_quote),
                  "kcs_price": str(policy.kcs_price) if policy.currency == "KCS" else None}
        try:
            with closing(sqlite3.connect(self.path)) as db, db:
                db.execute("INSERT INTO kucoin_orders VALUES (?, ?, 'UNKNOWN', NULL, NULL)",
                           (client_oid, json.dumps(intent)))
        except sqlite3.IntegrityError:
            raise Unavailable("duplicate clientOid or unresolved order") from None
        if self.logger:
            self.logger.info("KuCoin FOK submitted to injected port, clientOid=%s", client_oid)
        try:
            self.port.submit(payload.copy())
        except Exception:
            if self.logger:
                self.logger.warning("KuCoin FOK submission uncertain, clientOid=%s", client_oid)
        return self.reconcile()

    def reconcile(self):
        pending = self.pending()
        if pending is None:
            return None
        client_oid, encoded, state, recorded_id = pending
        intent = json.loads(encoded)
        payload = intent["payload"]
        start = self.client.clock()
        timeout = self.client.settings.receipt_timeout
        try:
            row = self.port.lookup(payload["symbol"], client_oid, timeout)
            if not isinstance(row, dict) or row.get("active") is not False:
                return Outcome(state)
            order_id = row.get("id")
            if (not isinstance(order_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", order_id)
                    or (recorded_id is not None and recorded_id != order_id)
                    or not all(row.get(key) == payload[key] for key in
                               ("clientOid", "symbol", "side", "type", "timeInForce"))
                    or number(row.get("size")) != Decimal(payload["size"])
                    or number(row.get("price")) != Decimal(payload["price"])):
                return Outcome(state)
            remaining = timeout - (self.client.clock() - start)
            if remaining <= 0:
                return Outcome(state)
            rows, complete = self.port.fills(payload["symbol"], order_id, remaining)
            if self.client.clock() - start >= timeout or complete is not True:
                return Outcome(state)
            outcome = settle(row, rows, intent)
        except (Unavailable, TimeoutError, OSError, TypeError, ArithmeticError, ValueError):
            return Outcome(state)
        if outcome.status == "UNKNOWN":
            return Outcome(state)
        with closing(sqlite3.connect(self.path)) as db, db:
            try:
                db.execute("UPDATE kucoin_orders SET state=?, order_id=?, outcome=? "
                           "WHERE client_oid=? AND state IN ('UNKNOWN', 'ANOMALOUS')",
                           (outcome.status, order_id, json.dumps(vars(outcome), default=str), client_oid))
            except sqlite3.IntegrityError:
                return Outcome(state)
        if self.trades:
            self.trades.info("KuCoin FOK result %s clientOid=%s orderId=%s size=%s funds=%s fees=%s",
                             outcome.status, client_oid, order_id, outcome.size, outcome.funds, outcome.fees)
        return outcome


def settle(row, fills, intent):
    order_id, payload = row["id"], intent["payload"]
    size = funds = Decimal(0)
    fees = {}
    seen = set()
    with localcontext() as ctx:
        ctx.prec = 100
        if not isinstance(fills, list):
            return Outcome("UNKNOWN")
        for fill in fills:
            if not isinstance(fill, dict):
                return Outcome("UNKNOWN")
            fill_id = fill.get("id")
            if (type(fill_id) is not int or fill_id <= 0 or fill_id in seen or fill.get("orderId") != order_id
                    or any(fill.get(k) != payload[k] for k in ("symbol", "side", "type"))):
                return Outcome("UNKNOWN")
            seen.add(fill_id)
            price = number(fill.get("price"))
            quantity = number(fill.get("size"))
            notional = number(fill.get("funds"))
            fee = number(fill.get("fee"), zero=True)
            currency = fill.get("feeCurrency")
            if not isinstance(currency, str) or currency not in {"USDT", "KCS", payload["symbol"].split("-")[0]}:
                return Outcome("ANOMALOUS", order_id)
            if number(fill.get("tax"), zero=True):
                return Outcome("ANOMALOUS", order_id)
            bound = Decimal(payload["price"])
            outside_limit = price > bound if payload["side"] == "buy" else price < bound
            if outside_limit or notional != quantity * price:
                return Outcome("ANOMALOUS", order_id)
            size += quantity
            funds += notional
            fees[currency] = fees.get(currency, Decimal(0)) + fee
        if (size != number(row.get("dealSize"), zero=True)
                or funds != number(row.get("dealFunds"), zero=True)):
            return Outcome("UNKNOWN")
        if size == 0:
            if number(row.get("fee"), zero=True) or number(row.get("tax"), zero=True):
                return Outcome("ANOMALOUS", order_id, size, funds)
            return Outcome("ZERO_FILL", order_id, size, funds)
        currency = intent["fee_currency"]
        buy = payload["side"] == "buy"
        base_fee = fees.get(payload["symbol"].split("-")[0], Decimal(0))
        net = size + (-base_fee if buy else base_fee)
        actual_quote_fee = fees.get("USDT", Decimal(0))
        if currency == "KCS":
            actual_quote_fee += fees.get("KCS", Decimal(0)) * Decimal(intent["kcs_price"])
        within_bound = (funds + actual_quote_fee <= Decimal(intent["maximum_quote"]) if buy
                        else funds - actual_quote_fee >= Decimal(intent["minimum_quote"]))
        complete = (size == Decimal(payload["size"]) and net == Decimal(intent["net"])
                    and set(fees) == {currency} and within_bound
                    and row.get("feeCurrency") == currency
                    and number(row.get("fee"), zero=True) == fees[currency]
                    and number(row.get("tax"), zero=True) == 0)
        return Outcome("FULL_FILL" if complete else "ANOMALOUS", order_id, size, funds, tuple(sorted(fees.items())))
