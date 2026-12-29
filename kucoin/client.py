"""Shared Classic Spot read client and full-volume quote calculations."""

from dataclasses import dataclass
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR, localcontext
import json
from threading import Lock, RLock
from types import MappingProxyType
from time import monotonic, time
from uuid import uuid4

import websocket

from arbitrage import BalanceSnapshot, MarketQuote
from network_read import ReadRequests, RpcError, read_budget

from .config import SYMBOLS, TOPIC, Settings, public_symbol
from .transport import ClassicRest, Unavailable, connect_ws


def number(value, *, zero=False):
    if not isinstance(value, (str, Decimal)) or len(str(value)) > 80:
        raise Unavailable("invalid KuCoin decimal")
    try:
        result = Decimal(value)
    except ArithmeticError:
        raise Unavailable("invalid KuCoin decimal") from None
    if not result.is_finite() or not (0 <= result < 10**24) or (not result and not zero):
        raise Unavailable("invalid KuCoin decimal")
    if result.as_tuple().exponent < -24:
        raise Unavailable("invalid KuCoin precision")
    return result


@dataclass(frozen=True)
class Symbol:
    name: str
    base_step: Decimal
    quote_step: Decimal
    price_step: Decimal
    minimum: Decimal
    maximum: Decimal
    min_funds: Decimal

    @classmethod
    def parse(cls, name, data):
        if (not public_symbol(name) or not isinstance(data, dict) or data.get("symbol") != name
                or data.get("baseCurrency") != name.split("-")[0] or data.get("quoteCurrency") != "USDT"
                or data.get("enableTrading") is not True):
            raise Unavailable("symbol trading metadata unavailable")
        result = cls(name, *(number(data.get(field)) for field in (
            "baseIncrement", "quoteIncrement", "priceIncrement", "baseMinSize", "baseMaxSize", "minFunds"
        )))
        if not result.base_step <= result.minimum <= result.maximum:
            raise Unavailable("invalid symbol size bounds")
        return result


@dataclass(frozen=True)
class Book:
    symbol: str
    asks: tuple
    bids: tuple
    exchange_ms: int
    received: float
    expires: float
    source: str


@dataclass(frozen=True)
class FeePolicy:
    currency: str
    increment: Decimal | None = None
    # KCS valuation bounds represent the policy used for estimation.
    kcs_price: Decimal | None = None
    expires: float | None = None


@dataclass(frozen=True)
class SideQuote:
    side: str
    net_size: Decimal
    gross_size: Decimal
    gross: Decimal
    fee: Decimal
    fee_currency: str
    fee_usdt: Decimal
    net_total: Decimal
    effective_price: Decimal
    available: Decimal
    worst: Decimal
    book: Book
    expires: float


@dataclass(frozen=True)
class Balance:
    available: Decimal
    held: Decimal


def levels(rows, maximum, reverse):
    if not isinstance(rows, list) or not 1 <= len(rows) <= maximum:
        raise Unavailable("invalid KuCoin depth size")
    result = []
    for row in rows:
        if not isinstance(row, list) or len(row) != 2:
            raise Unavailable("invalid KuCoin depth row")
        price, size = map(number, row)
        if result and (price >= result[-1][0] if reverse else price <= result[-1][0]):
            raise Unavailable("KuCoin depth is out of price order")
        result.append((price, size))
    return tuple(result)


def rounded(amount, step, mode=ROUND_CEILING):
    return (amount / step).to_integral_value(rounding=mode) * step


def amount_for_fee(side, target, step, rate, policy):
    if policy.currency != "base" or rate == 0:
        return target, Decimal(0)
    increment = number(policy.increment)
    factor = 1 - rate if side == "buy" else 1 + rate
    # Search around the exact proportional solution. Rounded base fees can
    # widen the interval by at most one confirmed fee increment.
    lower = target if side == "buy" else max(Decimal(0), target - increment)
    upper = target + increment if side == "buy" else target
    start = int(rounded(lower / factor, step, ROUND_FLOOR) / step)
    end = int(rounded(upper / factor, step) / step)
    if increment > step or end - start > 10000:
        raise Unavailable("base fee rounding policy does not prove exact size")
    for units in range(start, end + 1):
        gross = units * step
        fee = rounded(gross * rate, increment)
        if gross + (fee if side == "sell" else -fee) == target:
            return gross, fee
    raise Unavailable("exact net base amount cannot be matched")


def price_side(book, metadata, side, target, policy, rate, now, limit=None):
    if side not in {"buy", "sell"} or not now < book.expires or metadata.name != book.symbol:
        raise Unavailable("stale or invalid KuCoin quote")
    if policy.currency not in {"base", "quote", "KCS"}:
        raise Unavailable("KuCoin fee deduction currency is unverified")
    target = number(target)
    with localcontext() as ctx:
        ctx.prec = 100
        gross_size, base_fee = amount_for_fee(side, target, metadata.base_step, rate, policy)
        if gross_size % metadata.base_step or not metadata.minimum <= gross_size <= metadata.maximum:
            raise Unavailable("KuCoin size violates increments or limits")
        rows = book.asks if side == "buy" else book.bids
        eligible = [(p, q) for p, q in rows if limit is None or (p <= limit if side == "buy" else p >= limit)]
        # Get Symbol increments constrain NEW orders, not aggregated L2
        # observations (e.g. fractional remaining size or an older price tick).
        # Preserve the exchange's exact prices and sizes: rounding individual
        # levels would invent or discard liquidity. levels() and _accept() already
        # validate the snapshot; gross_size above and the tick-aligned limit
        # plus full-depth recheck in bounded_side still constrain new orders.
        available = sum((size for _, size in eligible), Decimal(0))
        left, gross = gross_size, Decimal(0)
        if available < left:
            raise Unavailable("insufficient KuCoin depth for full size" if limit is None else
                              "insufficient KuCoin depth at permitted limit")
        for price, size in eligible:
            taken = min(left, size)
            gross += price * taken
            left -= taken
            if left == 0:
                break
        if gross < metadata.min_funds:
            raise Unavailable("KuCoin order value below minimum")
        expires = book.expires
        if policy.currency == "quote":
            fee = rounded(gross * rate, metadata.quote_step)
            fee_usdt, fee_currency = fee, "USDT"
        elif policy.currency == "KCS":
            if policy.expires is None or not now < policy.expires < float("inf"):
                raise Unavailable("fresh KCS valuation unavailable")
            kcs_price = number(policy.kcs_price)
            fee = rounded(gross * rate / kcs_price, number(policy.increment))
            fee_usdt, fee_currency = fee * kcs_price, "KCS"
            expires = min(expires, policy.expires)
        else:
            fee, fee_usdt, fee_currency = base_fee, Decimal(0), book.symbol.split("-")[0]
        net = gross + (fee_usdt if side == "buy" else -fee_usdt)
        if net <= 0:
            raise Unavailable("invalid fee-adjusted quote")
        return SideQuote(side, target, gross_size, gross, fee, fee_currency, fee_usdt,
                         net, gross / gross_size, available, price, book, expires)


def bounded_side(book, metadata, side, quantity, policy, settings, clock):
    """Read-only FOK economics shared with the standalone offline planner."""
    first = price_side(book, metadata, side, quantity, policy, settings.fee, clock())
    buy = side == "buy"
    with localcontext() as ctx:
        ctx.prec = 100
        slip = settings.slippage
        limit = rounded(first.worst * (1 + slip if buy else 1 - slip), metadata.price_step,
                        ROUND_FLOOR if buy else ROUND_CEILING)
        selected = price_side(book, metadata, side, quantity, policy, settings.fee, clock(), limit)
        bound = limit * selected.gross_size
        fee_bound = kcs_debit = Decimal(0)
        if policy.currency == "quote":
            fee_bound = rounded(bound * settings.fee, metadata.quote_step)
            if not buy and settings.fee:
                fee_bound += metadata.quote_step
        elif policy.currency == "KCS":
            kcs_debit = rounded(max(bound, selected.gross) * settings.fee / policy.kcs_price,
                                policy.increment)
            fee_bound = kcs_debit * policy.kcs_price
        if not buy and bound < fee_bound:
            raise Unavailable("invalid fee-adjusted FOK bound")
    return selected, limit, bound, fee_bound, kcs_debit


class UnverifiedFeeTax(Unavailable):
    """A returned tax rate requires a separately verified debit policy."""


class KuCoin:
    def __init__(self, settings=Settings(), rest=None, *, clock=monotonic, wall=time, ws=connect_ws):
        self.settings, self.clock, self.wall, self.ws = settings, clock, wall, ws
        self.rest = rest if rest is not None else ClassicRest(settings, clock=clock, wall=wall)
        self._lock = RLock()
        self._books = {}
        self._high = {}
        self._symbols = {}
        self._fee_rates = {}
        self._epoch = 0
        self._balances = None
        self._balance_lock = RLock()
        self._snapshot_lock = Lock()
        self._snapshot_due = float("-inf")
        self._refreshing = False
        self._available = None
        self._feed_lock = Lock()
        self._ws_connect = ReadRequests()

    def symbol(self, name, *, refresh=False):
        with self._lock:
            if not refresh and name in self._symbols:
                return self._symbols[name]
        result = Symbol.parse(name, self.rest.request("symbol", name))
        with self._lock:
            if refresh:
                self._symbols[name] = result
            return self._symbols.setdefault(name, result)

    def taker_rate(self, symbol, side):
        """Observe the account's symbol rate without inferring its debit currency."""
        if symbol not in SYMBOLS or side not in {"buy", "sell"}:
            raise Unavailable("invalid KuCoin account fee request")
        with self._lock:
            cached = self._fee_rates.get(symbol)
        if cached is None or self.clock() >= cached[0]:
            rows = self.rest.request("fees", symbol)
            if (not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict)
                    or rows[0].get("symbol") != symbol):
                raise Unavailable("unexpected KuCoin account fee response")
            row = rows[0]
            rate = number(row.get("takerFeeRate"), zero=True)
            taxes = {side: number(row.get(f"{side}TaxRate", "0"), zero=True) for side in ("buy", "sell")}
            if rate >= 1 or any(value >= 1 for value in taxes.values()):
                raise Unavailable("invalid KuCoin account fee or tax rate")
            cached = (self.clock() + self.settings.balance_interval, rate, taxes)
            with self._lock:
                self._fee_rates[symbol] = cached
        if cached[2][side]:
            raise UnverifiedFeeTax("KuCoin account tax requires a verified debit policy")
        return cached[1]

    def _accept(self, symbol, data, source, epoch):
        if not public_symbol(symbol) or not isinstance(data, dict) or data.get("symbol", symbol) != symbol:
            raise Unavailable("unexpected KuCoin symbol")
        stamp = data.get("timestamp" if source == "WS" else "time")
        if type(stamp) is not int or "changes" in data or stamp <= 0:
            raise Unavailable("invalid KuCoin snapshot timestamp or shape")
        if source == "REST":
            sequence = data.get("sequence")
            if not isinstance(sequence, str) or not sequence.isascii() or not sequence.isdigit():
                raise Unavailable("invalid Classic Spot REST snapshot sequence")
        now, wall = self.clock(), int(self.wall() * 1000)
        age = (wall - stamp) / 1000
        if not -1 <= age < self.settings.freshness:
            raise Unavailable("stale or future KuCoin snapshot")
        maximum = 50 if source == "WS" else 100
        asks, bids = levels(data.get("asks"), maximum, False), levels(data.get("bids"), maximum, True)
        if bids[0][0] >= asks[0][0]:
            raise Unavailable("crossed KuCoin snapshot")
        with self._lock:
            if epoch != self._epoch:
                raise Unavailable("previous KuCoin connection generation")
            if stamp <= self._high.get(symbol, 0):
                current = self._books.get(symbol)
                if source == "REST" and current and now < current.expires and current.exchange_ms >= stamp:
                    return current
                raise Unavailable("out-of-order KuCoin snapshot")
            result = Book(symbol, asks, bids, stamp, now, now + self.settings.freshness - max(0, age), source)
            self._books[symbol], self._high[symbol] = result, stamp
            return result

    def ingest(self, message, epoch):
        if (not isinstance(message, dict) or message.get("type") != "message"
                or message.get("subject") != "level2"):
            raise Unavailable("unexpected KuCoin WS snapshot envelope")
        topic = message.get("topic")
        if not isinstance(topic, str) or not topic.startswith(TOPIC):
            raise Unavailable("unexpected KuCoin WS snapshot topic")
        return self._accept(topic[len(TOPIC):], message.get("data"), "WS", epoch)

    def disconnect(self):
        with self._lock:
            self._epoch += 1
            self._books = {key: book for key, book in self._books.items() if book.source == "REST"}
            return self._epoch

    def current_book(self, symbol, book):
        with self._lock:
            return self._books.get(symbol) is book and self.clock() < book.expires

    def snapshot(self, symbol, *, refresh=False):
        if not public_symbol(symbol):
            raise Unavailable("unknown KuCoin symbol")
        with self._lock:
            book = self._books.get(symbol)
            if not refresh and book is not None and self.clock() < book.expires:
                return book
            epoch = self._epoch
        return self._accept(symbol, self.rest.request("depth", symbol), "REST", epoch)

    def balances(self, *, refresh=False):
        with self._balance_lock:
            if not refresh and self._balances and self.clock() < self._balances[0]:
                return self._balances[1].copy()
            self._balances = None
            rows = self.rest.request("balances")
            if not isinstance(rows, list):
                raise Unavailable("invalid Classic Spot balances")
            result = {}
            with localcontext() as ctx:
                ctx.prec = 100
                for row in rows:
                    if not isinstance(row, dict) or row.get("type") != "trade":
                        raise Unavailable("unexpected Classic Spot balance type")
                    name = row.get("currency")
                    if not isinstance(name, str) or name in result or not name.isascii() or not name.isalnum():
                        raise Unavailable("invalid or duplicate balance currency")
                    available, held, total = (number(row.get(key), zero=True) for key in ("available", "holds", "balance"))
                    if available + held != total:
                        raise Unavailable("inconsistent Classic Spot balance")
                    result[name] = Balance(available, held)
            self._balances = (self.clock() + self.settings.balance_interval, result)
            return result.copy()

    def available_snapshot(self):
        """Share one account observation. A concurrent refresh never waits for I/O."""
        with self._snapshot_lock:
            start = self.clock()
            if self._refreshing:
                return None
            if start < self._snapshot_due:
                return self._available
            self._refreshing = True
            self._available = None
            self._snapshot_due = start + self.settings.balance_interval
        frame = None
        try:
            values = {asset: row.available for asset, row in self.balances(refresh=True).items()}
            received = self.clock()
            if received < self._snapshot_due:
                frame = BalanceSnapshot(MappingProxyType(values), received, self._snapshot_due)
            return frame
        finally:
            with self._snapshot_lock:
                self._available = frame
                self._refreshing = False

    def quotes(self, symbol, target, buy_policy, sell_policy):
        meta = self.symbol(symbol)
        book = self.snapshot(symbol)
        return tuple(price_side(book, meta, side, target, policy, self.settings.fee, self.clock())
                     for side, policy in (("buy", buy_policy), ("sell", sell_policy)))

    def opposing(self, symbol, atomic_scale, buy_policy, sell_policy):
        """Adapt to the existing full-volume DEX quote interface."""
        def quote(units):
            if type(units) is not int or units <= 0:
                raise RpcError("invalid KuCoin opposing volume")
            try:
                buy, sell = self.quotes(symbol, Decimal(units) / atomic_scale, buy_policy, sell_policy)
            except Unavailable as error:
                raise RpcError(str(error)) from None
            return MarketQuote(units, buy.gross, sell.gross, buy.fee_usdt,
                               sell.fee_usdt, min(buy.expires, sell.expires))

        return quote

    def run(self, stop, logger=None, *, symbols=None):
        if symbols is not None and (not symbols or not all(public_symbol(symbol) for symbol in symbols)):
            raise ValueError("unsupported KuCoin subscription symbols")
        if not self._feed_lock.acquire(blocking=False):
            raise RuntimeError("KuCoin public feed already running")
        try:
            self._run_feed(stop, logger, symbols)
        finally:
            self._feed_lock.release()

    def _run_feed(self, stop, logger, symbols):
        delay = 1
        while not stop.is_set():
            started = self.clock()
            try:
                with read_budget(float("inf"), stop):
                    self._session(stop, logger, symbols=symbols)
            except InterruptedError:
                return
            except Exception:
                if logger:
                    logger.warning("KuCoin public feed unavailable; REST fallback remains eligible")
            finally:
                self.disconnect()
            if self.clock() - started >= 30:
                delay = 1
            stop.wait(delay)
            delay = min(delay * 2, 60)

    def _session(self, stop, logger, *, symbols=None):
        payload = self.rest.request("token")
        try:
            token = payload["token"]
            server = next(item for item in payload["instanceServers"]
                          if item["protocol"] == "websocket" and item["encrypt"] is True)
            endpoint = server["endpoint"]
            interval, timeout = (server[k] / 1000 for k in ("pingInterval", "pingTimeout"))
            if not isinstance(token, str) or not token or not 0 < timeout <= 60 or not 0 < interval <= 60:
                raise ValueError
        except (KeyError, TypeError, ValueError, StopIteration):
            raise Unavailable("Classic Spot token response invalid") from None
        identity = uuid4().hex
        sock = self._ws_connect.call(
            lambda _: self.ws(endpoint, token, identity, self.settings), self.settings.timeout,
            discard=lambda channel: channel.close(timeout=1),
        )
        try:
            self._stream(sock, identity, interval, timeout, stop, logger, symbols=symbols)
        finally:
            sock.close(timeout=1)

    def _stream(self, sock, identity, interval, timeout, stop, logger, *, symbols=None):
        with self._lock:
            epoch = self._epoch
        initial_deadline = self.clock() + self.settings.timeout
        subscribe, ping, ping_by = None, None, None
        next_ping = float("inf")
        ready = False
        while not stop.is_set():
            now = self.clock()
            if (not ready and now >= initial_deadline) or (ping_by is not None and now >= ping_by):
                raise Unavailable("KuCoin WebSocket handshake or heartbeat expired")
            if now >= next_ping and ping is None:
                ping = uuid4().hex
                sock.send(json.dumps({"id": ping, "type": "ping"}))
                ping_by, next_ping = now + timeout, now + interval / 2
            sock.settimeout(min(0.5, self.settings.timeout))
            try:
                raw = sock.recv()
            except (TimeoutError, websocket.WebSocketTimeoutException):
                continue
            if not raw or len(raw) > 2**18:
                raise Unavailable("empty or oversized KuCoin frame")
            data = json.loads(raw)
            kind = data.get("type")
            if kind == "welcome" and data.get("id") == identity and subscribe is None:
                subscribe = uuid4().hex
                sock.send(json.dumps({"id": subscribe, "type": "subscribe",
                                      "topic": TOPIC + ",".join(symbols or SYMBOLS),
                                      "privateChannel": False, "response": True}))
            elif kind == "ack" and not ready and subscribe is not None and data.get("id") == subscribe:
                ready, next_ping = True, self.clock()
                if logger:
                    logger.info("KuCoin Classic Level 50 subscription active")
            elif kind == "pong" and ping is not None and data.get("id") == ping:
                ping, ping_by = None, None
            elif kind == "message" and ready:
                try:
                    self.ingest(data, epoch)
                except Unavailable:
                    if logger:
                        logger.debug("KuCoin Level 50 snapshot rejected")
            elif kind == "error":
                raise Unavailable("KuCoin public stream rejected request")
