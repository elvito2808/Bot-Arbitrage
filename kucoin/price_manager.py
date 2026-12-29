"""Independent, public-only, volume-specific KuCoin quote producer (QS02).

The cache is host-local, owner-only and atomically replaced. Consumers never
instantiate a client, wait for the producer or fall back to a live request.
The fee policy is supplied by the caller; estimates are not account fee proof.
"""
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass, replace
from decimal import Decimal, localcontext
from hashlib import sha256
import json
from math import isfinite
import os
import re
from pathlib import Path
import stat
from tempfile import NamedTemporaryFile
from threading import Lock
from time import monotonic, time

from network_read import read_budget

from .client import FeePolicy, KuCoin, amount_for_fee, bounded_side, number, rounded
from .config import Settings, public_symbol
from .transport import Unavailable

DEFAULT_INTERVAL = 15
DEFAULT_VALIDITY = 15
MAX_CACHE = 262144


def quote_failure(error):
    """Fixed diagnostic codes; never forward a provider response or endpoint."""
    message = str(error).lower()
    for phrase, reason, detail in (
        ("rate limit", "rate_limited", "rate_limited"),
        ("deadline", "read_timeout", "timeout"),
        ("timeout", "read_timeout", "timeout"),
        ("budget", "read_timeout", "timeout"),
        ("out-of-order", "out_of_order_snapshot", "stale_quote"),
        ("stale or future", "stale_or_future_snapshot", "stale_quote"),
        ("stale or invalid", "stale_snapshot", "stale_quote"),
        ("insufficient kucoin depth at permitted limit", "insufficient_depth_at_limit", "insufficient_depth"),
        ("insufficient kucoin depth", "insufficient_full_volume_depth", "insufficient_depth"),
        ("depth violates symbol", "depth_increment_mismatch", "invalid_data"),
        ("size violates increments", "requested_size_outside_limits", "invalid_data"),
        ("order value below minimum", "order_value_below_minimum", "invalid_data"),
        ("symbol trading metadata", "symbol_metadata_unavailable", "invalid_response"),
        ("symbol size bounds", "invalid_symbol_size_bounds", "invalid_response"),
        ("snapshot timestamp", "invalid_snapshot_timestamp", "invalid_response"),
        ("snapshot sequence", "invalid_snapshot_sequence", "invalid_response"),
        ("crossed kucoin", "crossed_orderbook", "invalid_response"),
        ("depth is out of price order", "invalid_depth_order", "invalid_response"),
        ("invalid kucoin depth", "invalid_depth_rows", "invalid_response"),
        ("invalid kucoin decimal", "invalid_decimal", "invalid_data"),
        ("invalid kucoin precision", "invalid_precision", "invalid_data"),
        ("kucoin rest request unavailable", "public_rest_failed", "unavailable"),
        ("fee-adjusted", "invalid_fee_economics", "invalid_data"),
    ):
        if phrase in message:
            return reason, detail
    if isinstance(error, ArithmeticError):
        return "arithmetic_error", "arithmetic"
    return "validation_failed", "invalid_data"


def _decimal(value):
    value = format(number(value, zero=True), "f")
    return value.rstrip("0").rstrip(".") if "." in value else value


def _wire_number(value, *, zero=False):
    # Multiplication of independently precision-bounded KuCoin decimals
    # can exceed number()'s single-wire-field 24-digit fractional limit.
    if not isinstance(value, str) or len(value) > 160:
        raise ValueError("invalid cached decimal")
    out = Decimal(value)
    if (not out.is_finite() or not 0 <= out < 10**48 or (not zero and not out)
            or out.as_tuple().exponent < -100):
        raise ValueError("invalid cached decimal")
    return out


@dataclass(frozen=True)
class Request:
    symbol: str
    amount: Decimal
    revision: str
    buy_policy: FeePolicy
    sell_policy: FeePolicy
    fee: Decimal = Decimal("0.001")
    slippage: Decimal = Decimal("0.0001")

    def __post_init__(self):
        if (not public_symbol(self.symbol) or not isinstance(self.amount, Decimal)
                or not isinstance(self.revision, str) or not 1 <= len(self.revision) <= 128
                or not re.fullmatch(r"[A-Za-z0-9._:-]+", self.revision)):
            raise ValueError("invalid price request")
        number(self.amount)
        Settings(fee=self.fee, slippage=self.slippage)
        number(self.fee, zero=True)
        number(self.slippage, zero=True)
        for policy in (self.buy_policy, self.sell_policy):
            if not isinstance(policy, FeePolicy) or policy.currency not in {"quote", "base", "KCS"}:
                raise ValueError("unsupported fee policy")
            if policy.currency == "quote" and any(v is not None for v in
                    (policy.increment, policy.kcs_price, policy.expires)):
                raise ValueError("unexpected quote fee policy fields")
            if policy.currency == "base":
                number(policy.increment)
                if policy.kcs_price is not None or policy.expires is not None:
                    raise ValueError("unexpected base fee policy fields")
            if policy.currency == "KCS":
                number(policy.increment)
                number(policy.kcs_price)
                if type(policy.expires) not in (int, float) or not isfinite(policy.expires):
                    raise ValueError("invalid KCS expiry")

    @property
    def key(self):
        def fee(policy):
            return [policy.currency, *(_decimal(x) if x is not None else None
                                       for x in (policy.increment, policy.kcs_price)), policy.expires]
        values = [self.symbol, _decimal(self.amount), self.revision, _decimal(self.fee),
                  _decimal(self.slippage), fee(self.buy_policy), fee(self.sell_policy)]
        return sha256(json.dumps(values, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


@dataclass(frozen=True)
class Side:
    size: Decimal
    gross: Decimal
    fee: Decimal
    fee_currency: str
    fee_usdt: Decimal
    net_total: Decimal
    price: Decimal
    limit: Decimal
    bound: Decimal
    fee_bound: Decimal
    kcs_debit: Decimal

    @classmethod
    def from_quote(cls, result):
        q, limit, bound, fee_bound, kcs_debit = result
        with localcontext() as ctx:
            ctx.prec = 80
            price = q.net_total / q.net_size
        return cls(q.gross_size, q.gross, q.fee, q.fee_currency, q.fee_usdt,
                   q.net_total, price, limit, bound, fee_bound, kcs_debit)

    def wire(self):
        return {key: str(value) for key, value in asdict(self).items()}

    @classmethod
    def parse(cls, row, request, side, base_step, quote_step):
        if not isinstance(row, dict) or set(row) != set(cls.__dataclass_fields__):
            raise ValueError("invalid side frame")
        positive = {"size", "gross", "net_total", "price", "limit", "bound"}
        values = {key: _wire_number(value, zero=key not in positive) for key, value in row.items()
                  if key != "fee_currency"}
        currency = row["fee_currency"]
        policy = request.buy_policy if side == "buy" else request.sell_policy
        expected = {"quote": "USDT", "base": request.symbol.split("-")[0], "KCS": "KCS"}[policy.currency]
        if currency != expected:
            raise ValueError("unexpected fee currency")
        with localcontext() as ctx:
            ctx.prec = 100
            size = values["size"]
            if policy.currency == "base":
                net_size = size - values["fee"] if side == "buy" else size + values["fee"]
                if net_size != request.amount or values["fee_usdt"] != 0:
                    raise ValueError("invalid base fee size")
            elif size != request.amount:
                raise ValueError("invalid quoted size")
            elif policy.currency == "quote" and values["fee"] != values["fee_usdt"]:
                raise ValueError("invalid USDT fee")
            elif policy.currency == "KCS" and values["fee"] * policy.kcs_price != values["fee_usdt"]:
                raise ValueError("invalid KCS fee")
            # Recompute every derived debit, not merely the price total. A
            # syntactically valid corrupt cache must not lower a reservation.
            expected_size, base_fee = amount_for_fee(side, request.amount, base_step, request.fee, policy)
            gross, bound = values["gross"], values["bound"]
            fee_bound = kcs_debit = Decimal(0)
            if policy.currency == "quote":
                fee = rounded(gross * request.fee, quote_step)
                fee_bound = rounded(bound * request.fee, quote_step)
                if side == "sell" and request.fee:
                    fee_bound += quote_step
            elif policy.currency == "KCS":
                fee = rounded(gross * request.fee / policy.kcs_price, policy.increment)
                kcs_debit = rounded(max(bound, gross) * request.fee / policy.kcs_price, policy.increment)
                fee_bound = kcs_debit * policy.kcs_price
            else:
                fee = base_fee
            if (size != expected_size or values["fee"] != fee or values["fee_bound"] != fee_bound
                    or values["kcs_debit"] != kcs_debit or side == "sell" and bound < fee_bound):
                raise ValueError("invalid derived fee economics")
            if (values["bound"] != size * values["limit"]
                    or values["net_total"] != values["gross"] + (
                        values["fee_usdt"] if side == "buy" else -values["fee_usdt"])
                    or (values["gross"] > values["bound"] if side == "buy"
                        else values["gross"] < values["bound"])):
                raise ValueError("invalid price economics")
        # Price is derived from the exact totals rather than trusting a stored rounded value.
        with localcontext() as ctx:
            ctx.prec = 80
            price = values["net_total"] / request.amount
        if values["price"] != price:
            raise ValueError("invalid effective price")
        return cls(**values, fee_currency=currency)


@dataclass(frozen=True)
class Frame:
    symbol: str
    amount: Decimal
    revision: str
    exchange_ms: int
    source: str
    base_step: Decimal
    quote_step: Decimal
    price_step: Decimal
    received: float
    published: float
    expires: float
    published_mono: float
    expires_mono: float
    buy: Side
    sell: Side

    def wire(self):
        return asdict(self) | {"amount": str(self.amount), "buy": self.buy.wire(), "sell": self.sell.wire(),
                               "base_step":str(self.base_step),"quote_step":str(self.quote_step),"price_step":str(self.price_step)}


class Cache:
    """Atomic cache on the same host; readers reject invalid/stale/mismatched data."""
    def __init__(self, path, *, wall=time, clock=monotonic):
        self.path, self.wall, self.clock = Path(path), wall, clock
        # A previous boot's monotonic clock cannot establish freshness.
        self.boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()

    def publish(self, frames):
        parent = self.path.parent.stat()
        if parent.st_uid != os.geteuid() or parent.st_mode & 0o022:
            raise OSError("price cache parent is not owner controlled")
        body = json.dumps({"version": 2, "boot": self.boot, "frames": {k: v.wire() for k, v in frames.items()}},
                          separators=(",", ":"), allow_nan=False).encode()
        if len(body) > MAX_CACHE:
            raise ValueError("price cache beyond size bound")
        temp = None
        try:
            with NamedTemporaryFile(dir=self.path.parent, prefix=".kucoin-prices-", delete=False) as out:
                temp = out.name
                os.fchmod(out.fileno(), 0o600)
                out.write(body)
                out.flush()
                os.fsync(out.fileno())
            os.replace(temp, self.path)
        finally:
            if temp is not None and os.path.exists(temp):
                os.unlink(temp)

    def read(self, request, *, validity=DEFAULT_VALIDITY):
        """One bounded local read; any error is a cache miss."""
        if type(validity) is not int or validity <= 0:
            raise ValueError("invalid cache validity")
        try:
            fd = os.open(self.path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
            with os.fdopen(fd, "rb") as source:
                st = os.fstat(source.fileno())
                if (not stat.S_ISREG(st.st_mode) or st.st_uid != os.geteuid()
                        or st.st_mode & 0o077 or st.st_size > MAX_CACHE):
                    return None
                raw = source.read(MAX_CACHE + 1)
            if len(raw) > MAX_CACHE:
                return None
            body = json.loads(raw)
            if type(body["version"]) is not int or body["version"] != 2 or body["boot"] != self.boot:
                return None
            row = body["frames"][request.key]
            if (set(row) != set(Frame.__dataclass_fields__)
                    or row["symbol"] != request.symbol or row["revision"] != request.revision
                    or number(row["amount"]) != request.amount or type(row["exchange_ms"]) is not int
                    or row["exchange_ms"] <= 0 or row["source"] not in ("REST", "WS")):
                return None
            stamps = [row[k] for k in ("received", "published", "expires", "published_mono", "expires_mono")]
            if any(type(x) not in (float, int) or not isfinite(x) for x in stamps):
                return None
            received, published, expires, pub_mono, exp_mono = stamps
            now, mono = self.wall(), self.clock()
            if any(policy.currency == "KCS" and mono >= policy.expires
                   for policy in (request.buy_policy, request.sell_policy)):
                return None
            if not (received <= published <= now < min(expires, received + validity,
                      row["exchange_ms"] / 1000 + validity)
                    and row["exchange_ms"] / 1000 <= published + 1
                    and pub_mono <= mono < min(exp_mono, pub_mono + validity)):
                return None
            increments = {k: number(row[k]) for k in ("base_step","quote_step","price_step")}
            buy, sell = (Side.parse(row[side], request, side, increments["base_step"], increments["quote_step"])
                         for side in ("buy", "sell"))
            with localcontext() as ctx:
                ctx.prec = 100
                if any(s.size % increments["base_step"] or s.limit % increments["price_step"] for s in (buy,sell)):
                    return None
            return Frame(**(row | increments | {"amount": request.amount, "buy": buy, "sell": sell}))
        except (OSError, KeyError, TypeError, ValueError, ArithmeticError, Unavailable, AttributeError):
            return None


class Manager:
    """One producer, independent of Worker cycles; one snapshot per symbol per refresh."""
    def __init__(self, cache, requests, *, interval=DEFAULT_INTERVAL, validity=DEFAULT_VALIDITY,
                 client=None):
        if any(type(x) is not int or x <= 0 for x in (interval, validity)):
            raise ValueError("invalid price refresh settings")
        self.requests = tuple(requests)
        if (not self.requests or len(self.requests) > 32
                or any(not isinstance(r, Request) for r in self.requests)
                or len({r.key for r in self.requests}) != len(self.requests)):
            raise ValueError("invalid or duplicate price requests")
        self.cache, self.interval, self.validity = cache, interval, validity
        self.client = client if client is not None else KuCoin(Settings(freshness=validity))
        self._refresh_lock = Lock()
        self._frames = {}
        self.observer = None

    def _report(self, method, *args):
        # Optional local projection only; it must never change producer outcomes.
        try:
            if self.observer is not None:getattr(self.observer,method)(*args)
        except Exception:pass

    def _symbol(self, symbol, requests, stop):
        started=self.cache.clock()
        stage="kucoin_metadata"
        try:
            with read_budget(self.interval, stop):
                metadata = self.client.symbol(symbol, refresh=True)
                stage="kucoin_depth"
                book = self.client.snapshot(symbol, refresh=True)
        except (Unavailable, OSError, ArithmeticError, ValueError, TypeError, KeyError) as error:
            message=str(error).lower()
            reason="rate_limited" if "rate limit" in message else "timeout" if any(w in message for w in ("deadline","timeout","budget")) else "read_failed"
            self._report("market_read",symbol,False,reason,self.cache.wall(),(self.cache.clock()-started)*1000,stage)
            specific,detail=quote_failure(error)
            self._report("market_failure",symbol,stage,specific,detail,None,None)
            return {}
        self._report("market_read",symbol,True,"read_ok",self.cache.wall(),(self.cache.clock()-started)*1000,stage)
        frames = {}
        for request in requests:
            side=None
            try:
                settings = replace(self.client.settings, fee=request.fee, slippage=request.slippage)
                sides={}
                for side, policy in (("buy", request.buy_policy), ("sell", request.sell_policy)):
                    sides[side]=bounded_side(book,metadata,side,request.amount,policy,settings,self.client.clock)
                side=None
                buy,sell=sides["buy"],sides["sell"]
                mono, now = self.client.clock(), self.cache.wall()
                received = now - (mono - book.received)
                expires = min(received + self.validity, book.exchange_ms / 1000 + self.validity,
                              now + min(buy[0].expires, sell[0].expires) - mono)
                if not received <= now < expires or book.exchange_ms / 1000 > now + 1:
                    self._report("market_failure",symbol,"kucoin_price","expired_or_future_frame","stale_quote",request.amount,None)
                    continue
                published_mono = self.cache.clock()
                frames[request.key] = Frame(symbol, request.amount, request.revision, book.exchange_ms,
                                            book.source, metadata.base_step, metadata.quote_step, metadata.price_step,
                                            received, now, expires, published_mono,
                                            published_mono + expires - now,
                                            Side.from_quote(buy), Side.from_quote(sell))
            except (Unavailable, ValueError, ArithmeticError) as error:
                specific,detail=quote_failure(error)
                self._report("market_failure",symbol,"kucoin_price",specific,detail,request.amount,side)
                continue
        return frames

    def refresh(self, stop=None):
        if not self._refresh_lock.acquire(blocking=False):
            return False
        try:
            groups = {r.symbol: tuple(x for x in self.requests if x.symbol == r.symbol) for r in self.requests}
            with ThreadPoolExecutor(max_workers=len(groups)) as pool:
                tasks = {pool.submit(self._symbol, symbol, rows, stop): rows for symbol, rows in groups.items()}
                for task in as_completed(tasks):
                    if stop is not None and stop.is_set():
                        return False
                    observed = task.result()
                    # Publish each finished symbol without waiting for the
                    # other one. Retain the other's still-fresh original frame.
                    for request in tasks[task]:
                        self._frames.pop(request.key, None)
                    self._frames.update(observed)
                    mono = self.cache.clock()
                    self._frames = {k: v for k, v in self._frames.items() if mono < v.expires_mono}
                    try:self.cache.publish(self._frames)
                    except (OSError,ValueError,TypeError):
                        self._report("market_publish_failed",tasks[task][0].symbol)
                        raise
                    if self.observer is not None:
                        # Show only the same validated file frames the workers can consume.
                        # No added exchange request or worker-side wait.
                        verified=[]
                        for request in tasks[task]:
                            frame=self.cache.read(request,validity=self.validity)
                            if frame is not None:
                                verified.append(frame)
                            elif request.key in observed:
                                self._report("market_failure",request.symbol,"publish","cache_frame_rejected","no_usable_price",request.amount,None)
                        self._report("market_frames",tasks[task][0].symbol,tuple(verified))
            return True
        finally:
            self._refresh_lock.release()

    def run(self, stop, logger=None):
        while not stop.is_set():
            start = self.cache.clock()
            try:
                self.refresh(stop)
            except (OSError, Unavailable, ValueError, TimeoutError, InterruptedError):
                if logger:
                    logger.warning("KuCoin price cache refresh unavailable")
            stop.wait(max(0, self.interval - (self.cache.clock() - start)))
