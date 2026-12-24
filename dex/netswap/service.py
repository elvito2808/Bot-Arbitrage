"""METIS service. One execution mode covers all enabled routes."""
import notify_events as notify
import telemetry_writer as telemetry
import finance_publish as finance
from dataclasses import dataclass, replace
from decimal import Decimal
import json
import sqlite3
from time import monotonic
from threading import Event, Lock

from arbitrage import BalanceSnapshot, Evidence, Leg, ZERO, evaluate
from dex.netswap.config import M_USDC, Settings, NATIVE_SCALE, STABLE_SCALE
from dex.netswap.client import NetSwap
from rpc import RpcError, TransportError, failure_reason
from kucoin.client import FeePolicy, price_side
from kucoin.config import Settings as KuCoinSettings
from kucoin.transport import Unavailable
from logging_utils import MetisCycleLog
from dex.netswap.simulation import IntegratedMetisWorker
from network_read import read_budget
from workers import reload_values


@dataclass(frozen=True)
class ServiceSettings(Settings):
    usdc: Settings | None = None
    retry_interval: int = 5
    mode: str = "Dry-Run"
    kucoin: KuCoinSettings = KuCoinSettings(freshness=10)


def config(path):
    raw = json.loads(path.read_text())
    if not isinstance(raw, dict):
        raise ValueError("configuration must be a JSON object")
    if raw.get("mode") not in ("Dry-Run", "Normal"):
        raise ValueError("expected Dry-Run or Normal")
    allowed = {"mode", "amount", "interval", "retry_interval", "balance_interval", "profit_threshold",
               "max_loss", "second_leg_retries", "enabled", "usdc", "quote_validity", "liquidity_interval", "receipt_timeout",
               "gas_multiplier", "max_attempts", "slippage_bps", "deadline", "fee_cap",
               "allowance_cap", "reserve", "log_level", "kucoin"}
    if raw.keys() - allowed:
        raise ValueError("unknown service setting")
    retry = raw.pop("retry_interval", 5)
    if type(retry) is not int or retry < 1:
        raise ValueError("invalid retry interval")
    mode = raw.pop("mode")
    raw["second_leg_retries"] = 0  # Accept legacy files without enabling retries.
    usdc = raw.pop("usdc", None)
    if usdc is not None and (not isinstance(usdc, dict) or usdc.keys() - {"amount", "enabled", "profit_threshold"}):
        raise ValueError("invalid usdc settings")
    for key in ("fee_cap", "allowance_cap", "reserve"):
        if key in raw:
            if not isinstance(raw[key], str):
                raise ValueError("expected decimal string")
            try:
                raw[key] = Decimal(raw[key])
            except ArithmeticError:
                raise ValueError("invalid monetary setting") from None
    market = raw.pop("kucoin", {})
    if not isinstance(market,dict) or set(market) - {"freshness","slippage","receipt_timeout","timeout","ipv4"}:
        raise ValueError("invalid KuCoin configuration")
    if "slippage" in market:
        if not isinstance(market["slippage"],str):
            raise ValueError("expected decimal string")
        try:
            market["slippage"] = Decimal(market["slippage"])
        except ArithmeticError:
            raise ValueError("invalid KuCoin slippage") from None
    kucoin = replace(KuCoinSettings(freshness=10), **market,
                     balance_interval=raw.get("balance_interval",1800))
    base = Settings(**reload_values(raw))
    second = None
    if usdc is not None:
        controls = {"amount": Decimal("50"), "profit_threshold": Decimal("0.15"), "enabled": True}
        second = replace(base, **(controls | reload_values(usdc)))
    return ServiceSettings(**vars(base), usdc=second, retry_interval=retry, mode=mode, kucoin=kucoin), retry


def apply_market_settings(market, settings):
    """Apply shared managed config to market and its REST transport."""
    market.settings = settings.kucoin
    market.rest.settings = settings.kucoin


@dataclass(frozen=True)
class Snapshot:
    dex: object
    book: object
    metadata: object
    expires: float


def diagnostic(stage, error):
    """Use only fixed labels, never provider text, account details or URLs."""
    if isinstance(error, Unavailable) and str(error) == "balance refresh required":
        return f"{stage}: missing paper balance frame; reload SQLite inventory"
    if isinstance(error, Unavailable):
        stage += " / KuCoin API"
    elif isinstance(error, RpcError):
        stage += " / Metis RPC"
    if isinstance(error, json.JSONDecodeError):
        return f"{stage}: invalid JSON line {error.lineno} column {error.colno}"
    if isinstance(error, OSError) and error.errno:
        return f"{stage}: {type(error).__name__} errno={error.errno}"
    if isinstance(error, ValueError) and stage.startswith("Configuration reload"):
        return f"{stage}: invalid setting; check mode, amounts, intervals and enabled flags"
    if isinstance(error, BlockingIOError):
        return f"{stage}: another process holds the lock"
    if isinstance(error, sqlite3.Error):
        return f"{stage}: execution database error ({getattr(error, 'sqlite_errorname', 'SQLite')})"
    reason = failure_reason(error)
    if isinstance(error, (RpcError, Unavailable)):
        # Map known failures to fixed categories without echoing any exception arguments.
        message = str(error).lower()
        for keyword, category in (("timeout", "timeout"), ("expired", "expired observation"),
                                  ("429", "rate limited"), ("dns", "DNS resolution failed"),
                                  ("tls", "TLS failure"), ("reorg", "block reorganized"),
                                  ("depth", "insufficient depth"), ("credential", "credentials unavailable"),
                                  ("allowance", "check allowance and stable balance"),
                                  ("nonce", "ambiguous or unavailable nonce"),
                                  ("insufficient", "insufficient funds or reserve"),
                                  ("gas", "gas estimate or cap invalid"),
                                  ("signing", "wallet key mismatch or signing failure"),
                                  ("clock", "exchange time or request deadline invalid"),
                                  ("mode", "service mode or runtime gate changed"),
                                  ("chain", "check chain ID"), ("rest", "REST request failed")):
            if keyword in message:
                reason = category
                break
    return f"{stage}: {type(error).__name__} ({reason})"


def initialize(routes, stop, log, *, reconnect=False):
    """Connect once, validate all routes, then inspect reserves."""
    active = [dex for dex in routes if dex.settings.enabled]
    if not active:
        return False
    delay = 1
    while not stop.is_set():
        try:
            active[0].connect()
            if stop.is_set():
                return False
            if reconnect and all(dex.validated or dex.invalid for dex in active):
                for dex in active:
                    dex.disconnected = False
                notify.emit("ok", key="Metis connection")
                return True
            for dex in active:
                try:
                    dex.validate(connected=True)
                    dex.invalid = False
                    notify.emit("ok", key="Validation " + dex.stable_token)
                except TransportError:
                    raise
                except (RpcError, ValueError) as error:
                    dex.invalid = True
                    notify.emit("error", key="Validation " + dex.stable_token, critical=True)
                    log.error("%s disabled: %s", dex.stable_token, diagnostic("validation", error))
            for dex in active:
                if dex.validated:
                    try:
                        dex.liquidity()
                        notify.emit("ok", key="Liquidity " + dex.stable_token)
                    except TransportError:
                        raise
                    except RpcError:
                        notify.emit("error", key="Liquidity " + dex.stable_token)
                        log.warning("Initial liquidity unavailable for %s", dex.stable_token)
            notify.emit("ok", key="Metis connection")
            return any(dex.validated for dex in active)
        except (RpcError, OSError) as error:
            notify.health("Metis", "Disconnected")
            notify.emit("error", key="Metis connection")
            log.warning("%s; retry in %ss", diagnostic("Metis connection", error), delay)
            stop.wait(delay)
            delay = min(delay * 2, 60)
    return False


def monitor_liquidity(routes, stop, interval, log, lock):
    while not stop.wait(interval() if callable(interval) else interval):
        with lock:
            for dex in routes():
                if dex.validated and dex.liquid is False:
                    try:
                        if dex.liquidity():
                            notify.emit("ok", key="Liquidity " + dex.stable_token)
                            log.info("Liquidity restored for %s", dex.stable_token)
                    except RpcError as error:
                        notify.emit("error", key="Liquidity " + dex.stable_token)
                        log.warning("%s", diagnostic("liquidity", error))


class BalanceTimer:
    """One reader. A request during a read supersedes its result."""
    def __init__(self, clock=monotonic):
        self.clock = clock
        self.wake = Event()
        self.until = 0

    def request(self):
        self.wake.set()

    def ready(self):
        return not self.wake.is_set() and self.clock() < self.until

    def run(self, stop, read, interval, retry, log, stage, *, timing=None):
        while not stop.is_set():
            self.until = 0
            self.wake.clear()
            if stop.is_set():
                break
            if timing:
                current = timing()
                interval, retry = current.balance_interval, current.retry_interval
            due = self.clock() + interval
            try:
                read()
                if self.clock() >= due:
                    raise TimeoutError("balance frame expired during read")
                notify.emit("ok", key="Balance refresh")
                self.until = due
                delay = max(0, due - self.clock())
            except (ValueError, RuntimeError, OSError, ArithmeticError, KeyError, TypeError, sqlite3.Error) as error:
                if not stop.is_set():
                    detail = (f"{stage}: expired balance frame during refresh" if self.clock() >= due
                              else diagnostic(stage, error))
                    notify.emit("error", key="Balance refresh")
                    log.error("%s; retry in %ss", detail, retry)
                delay = retry
            if not stop.is_set():
                self.wake.wait(delay)


class MissionWorker(IntegratedMetisWorker):
    def __init__(self, dex, wallet, market, ledger, trades, logger):
        super().__init__(dex, wallet, market, logger=logger)
        self.ledger, self.trades = ledger, trades
        self.observed = None
        self.timer = BalanceTimer(self.clock)
        self.snapshots = {}
        self.cycle_lock = Lock()
        self.frame_lock = Lock()
        self.frame = None

        self.configure(dex.settings)

    def configure(self, settings):
        with self.cycle_lock:
            self.dex.settings = settings
            routes = {"m.USDT": self.dex} if settings.enabled else {}
            second = getattr(settings, "usdc", None)
            if second and second.enabled:
                routes["m.USDC"] = NetSwap(self.dex.rpc, self.dex.deployment, second, clock=self.clock,
                                          wall_clock=self.dex.wall_clock, logger=self.logger, stable_token=M_USDC)
            self.routes = routes
            self.snapshots.clear()
            with self.frame_lock:
                self.frame = None

    def _publish_inventory(self):
        # The same mutex covers SQLite commits, reads and frame publication.
        self.frame = None
        finance.clear_balance()
        inventory = self.ledger.inventory()
        notify.emit("balance", values=notify.paper(inventory))
        now = self.clock()
        expires = now + self.dex.settings.balance_interval
        frames = {venue: BalanceSnapshot(amounts, now, expires) for venue, amounts in inventory.items()}
        self.frame = set(self.routes), frames, expires
        finance.balance("Dry-Run",inventory,interval=self.dex.settings.balance_interval,
                        reserve=max((d.settings.reserve for d in self.routes.values()),default=None))

    def refresh(self):
        with self.frame_lock:
            self._publish_inventory()

    def diagnose(self, dex, market):
        prior, self.observed = self.observed, None
        with read_budget(5):
            block, anchor = notify.observed("Metis", dex._head)
            real = {}
            for stable, route in self.routes.items():
                if route.invalid:
                    continue
                real[stable] = notify.observed("Metis", dex.balances, self.wallet, block, token=route.stable_token)
            if notify.observed("Metis", dex._hash, block) != anchor:
                notify.health("Metis", "Read failed")
                raise RpcError("balance block reorganized")
            exchange = notify.observed("KuCoin", market.balances, refresh=True) if market.rest.credentials else None
        if prior is not None and prior != (real, exchange):
            self.logger.warning("Real balances or allowances changed (diagnostic only)")
        self.observed = real, exchange
        self.logger.info("Real wallet diagnostics refreshed for %d routes; KuCoin balances %s",
                         len(real), "observed" if exchange is not None else "disabled")

    def quotes(self):
        observed, frame = {}, {}
        for stable, dex in self.routes.items():
            try:
                quote = notify.observed("Metis", dex.quote, frame)
                if self.clock() < quote.expires:
                    observed[stable] = quote
                    notify.emit("ok", key="Quote " + stable)
            except RpcError as error:
                notify.emit("error", key="Quote " + stable)
                self.logger.warning("%s buy/sell unavailable: %s", stable, diagnostic("route quote", error))
        if not observed:
            self.snapshots = {}
            return {}
        metadata = self.market.symbol(self.symbol)
        book = notify.observed("KuCoin", self.market.snapshot, self.symbol)
        snapshots = {}
        for stable, quote in observed.items():
            expires = min(quote.expires, book.expires)
            if self.clock() >= expires:
                continue
            snapshots[stable] = Snapshot(quote, book, metadata, expires)
        self.snapshots = snapshots
        return snapshots

    def dex_leg(self, stable, quote, side):
        dex = self.routes[stable]
        dex._require_fresh(quote)
        intent = dex._prepare_intent(side.upper(), quote, self.wallet)
        if side == "buy" and intent.limit > dex.settings.allowance_cap * STABLE_SCALE:
            raise RpcError("swap exceeds simulated allowance policy")
        required = (("METIS", dex.settings.reserve + Decimal(intent.value) / NATIVE_SCALE),)
        cost = quote.owner_cost(side)
        limit = Decimal(intent.limit) / STABLE_SCALE
        if side == "buy":
            required += ((stable, limit + cost),)
        amount = self._amount(quote)
        gross = Decimal(quote.buy if side == "buy" else quote.sell) / STABLE_SCALE
        return Leg(self.venue, self.base, stable, side, amount, amount, gross, limit,
                   cost, ZERO, None, None, required,
                   "NetSwap router", quote.received, quote.expires, Evidence.INDICATIVE,
                   notes=("owner 0.3% aggregate including embedded pool", "simulated swap allowance and nonce",), embedded=("pool fee and price impact",),
                   source_timestamp=quote.block_hash, bound_available=False, asset_costs=((stable, cost),))

    def market_leg(self, snap, side, amount):
        self.fee_policies[side] = FeePolicy("quote")
        self.verified_account_fees = False
        rate = Decimal("0.001")
        self.market.settings = replace(self.market.settings, fee=rate)
        try:
            leg = self._market_leg(snap.metadata, snap.book, side, amount)
        except Unavailable as error:
            raise RpcError("exact-volume depth or FOK bounds unavailable") from error
        return replace(leg, notes=("owner 0.1% USDT assumption",), funding_unknown=())

    def candidates(self, snapshots, frame, filled, market_legs, report=None):
        candidates = []
        for stable, snap in snapshots.items():
            if stable in filled or stable not in frame[0]:
                continue
            dex = self.routes[stable]
            for side, other in (("buy", "sell"), ("sell", "buy")):
                try:
                    try:
                        gross_book = price_side(snap.book, snap.metadata, other, dex.settings.amount,
                                                FeePolicy("quote"), ZERO, self.clock())
                    except Unavailable as error:
                        notify.emit("error", key=f"Depth {stable} {side}")
                        self.logger.warning("METIS/%s %s exact-size depth unavailable: %s", stable, side, diagnostic("depth or route", error))
                        continue
                    telemetry.cex_quote(other,dex.settings.amount,gross_book,snap.book)
                    if report is not None:
                        report.market.setdefault(stable, {})[other] = gross_book.gross / dex.settings.amount
                    self.logger.debug("Paper quote METIS/%s %s size=%s DEX buy/sell=%s/%s "
                                     "KuCoin depth gross=%s before fees", stable, side, dex.settings.amount,
                                     snap.dex.buy_price, snap.dex.sell_price, gross_book.gross)
                    key = (other, dex.settings.amount)
                    if key not in market_legs:
                        try:
                            market_legs[key] = self.market_leg(snap, other, dex.settings.amount)
                        except Unavailable as error:
                            self.logger.warning("KuCoin depth unavailable for %s: %s", other, type(error).__name__)
                            market_legs[key] = None
                    market = market_legs[key]
                    if market is None:
                        notify.emit("error", key=f"Depth {stable} {side}")
                        continue
                    notify.emit("ok", key=f"Depth {stable} {side}")
                    self.logger.debug("Exact-volume KuCoin %s amount=%s gross=%s fee=%s", other, market.target,
                                     market.gross, market.observed_cost)
                    leg = self.dex_leg(stable, snap.dex, side)
                    buy, sell = (leg, market) if side == "buy" else (market, leg)
                    if self.clock() >= min(buy.expires, sell.expires):
                        continue
                    result = evaluate(buy, sell, frame[1], dex.settings.profit_threshold, clock=self.clock)
                    finance.paper(stable,side,buy,sell,result,dex.settings.profit_threshold,self.clock,frame[2])
                    notify.emit("ok", key=f"Pricing {stable} {side}")
                    gross = sell.gross - buy.gross
                    pre_gas = gross - market.observed_cost
                    q = snap.dex
                    spot = Decimal(q.stable_reserve) * q.amount / q.native_reserve / STABLE_SCALE
                    no_fee = (Decimal(q.stable_reserve) * q.amount /
                              (q.native_reserve - q.amount if side == "buy" else q.native_reserve + q.amount)
                              / STABLE_SCALE)
                    self.logger.debug("METIS/%s %s amount=%s gross_buy=%s gross_sell=%s gross_spread=%s "
                                     "pool_fee_and_rounding=%s price_impact=%s fee_per_1000=%s KuCoin_fee=%s "
                                     "owner_incremental_cost=%s before_residual=%s owner_net=%s funding=%s reasons=%s (1:1 estimate)",
                                     stable, side, leg.target, buy.gross, sell.gross, gross, abs(leg.gross - no_fee),
                                     abs(no_fee - spot), q.fee_rate, market.observed_cost, leg.observed_cost,
                                     pre_gas, result.estimated_profit, result.funding, result.reasons)
                    if report is not None and result.estimated_profit is not None:
                        report.totals[stable, side] = (buy.gross + buy.observed_cost,
                                                       sell.gross - sell.observed_cost, result.estimated_profit)
                        if result.funding == "unknown":
                            report.incomplete = True
                    if report is not None:
                        notify.opportunity(stable, side, dex.settings.amount, result.estimated_profit,
                                           "below threshold" if not result.estimated_above_threshold else
                                           "eligible" if result.funding == "sufficient" else
                                           f"funding {result.funding}")
                    if result.estimated_above_threshold:
                        if report is not None:
                            report.opportunity(stable, side, result.estimated_profit, dex.settings.profit_threshold)
                        if result.funding != "sufficient":
                            reason = ("Insufficient balance" if result.funding == "insufficient" else "Balance unavailable")
                            self.logger.warning("Arbitrage skipped: Metis_%s, %s Netswap: %s; %s",
                                                stable, side.capitalize(), reason, "; ".join(result.reasons))
                    if result.estimated_above_threshold and result.funding == "sufficient":
                        if report is not None:
                            report.eligible.add((stable, side))
                        candidates.append((result.estimated_profit, stable, side, buy, sell, result))
                except (TransportError, OSError, Unavailable):
                    # An unavailable shared RPC or exchange invalidates the batch.
                    raise
                except (ValueError, KeyError, TypeError, ArithmeticError, RpcError) as error:
                    notify.emit("error", key=f"Pricing {stable} {side}")
                    self.logger.warning("METIS/%s %s blocked (%s)", stable, side, diagnostic("depth or route", error))
        return sorted(candidates, key=lambda row: row[0], reverse=True)

    def assess(self, stop):
        with self.cycle_lock:
            finance.clear()
            report = MetisCycleLog(self.logger, {s: dex.settings.amount for s, dex in self.routes.items()})
            try:
                self._assess(stop, report)
            except Exception:
                report.incomplete = True
                finance.clear()
                raise
            finally:
                report.finish()

    def _assess(self, stop, report):
        with self.frame_lock:
            if self.frame and self.clock() >= self.frame[2]:
                self.logger.info("Expired paper balance frame; reloading SQLite inventory")
                self._publish_inventory()
            frame = self.frame
        if not frame:
            raise Unavailable("balance refresh required")
        snapshots = self.quotes()
        for stable, snap in snapshots.items():
            report.dex[stable] = {"sell": snap.dex.sell_price, "buy": snap.dex.buy_price}
        filled = set()
        market_legs = {}
        while snapshots.keys() - filled and not stop.is_set():
            if frame is None or self.clock() >= frame[2]:
                self.logger.info("Paper balance frame expired during quotes; skipping stale cycle")
                return
            try:
                candidates = self.candidates(snapshots, frame, filled, market_legs, None if filled else report)
                notify.emit("ok", key="Shared market")
            except Unavailable as error:
                notify.emit("error", key="Shared market")
                finance.clear()
                self.logger.warning("Shared market observation unavailable: %s", diagnostic("market", error))
                return
            for _, stable, side, buy, sell, result in candidates:
                dex, snap = self.routes[stable], snapshots[stable]
                try:
                    dex.require_current(snap.dex)
                    notify.emit("ok", key="Freshness " + stable)
                except RpcError as error:
                    finance.update(stable,side,"expired")
                    notify.emit("error", key="Freshness " + stable)
                    self.logger.warning("Quote discarded: %s", diagnostic("final freshness check", error))
                    continue
                deadline = min(snap.expires, frame[2], buy.expires, sell.expires)

                def admitted():
                    return (not stop.is_set() and self.clock() < deadline and
                            self.market.current_book(self.symbol, snap.book))

                if notify.drain(stop):
                    return
                with self.frame_lock:
                    if self.frame is not frame or not admitted():
                        finance.update(stable,side,"blocked")
                        continue
                    route = "METIS" if stable == "m.USDT" else "METIS/m.USDC"
                    status = self.ledger.trade(route, side, buy, sell, result, dex.settings.profit_threshold,
                                               self.clock, admitted=admitted, allow_reset=False)
                finance.update(stable,side,status)
                self.trades.info("Dry-Run METIS/%s %s/%s/%s amount=%s %s costs=%s,%s estimated net USDT=%s",
                                 stable, snap.dex.block_hash, snap.book.exchange_ms, side, buy.target, status,
                                 buy.asset_costs, sell.asset_costs, result.estimated_profit)
                if status == "filled_dry_run":
                    filled.add(stable)
                    finance.update(stable,"sell" if side=="buy" else "buy","route_filled","unknown")
                    self.refresh()
                    self.logger.debug("Balances updated (Dry-Run inventory)")
                    self.timer.request()
                    with self.frame_lock:
                        frame = self.frame
                    break
            else:
                return
