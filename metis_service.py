"""METIS service. Dry-Run is read-only and Normal requires explicit owner authorization."""
import argparse
from contextlib import contextmanager
import fcntl
import os
from dataclasses import dataclass, replace
from decimal import Decimal
import json
from pathlib import Path
import signal
import sqlite3
from time import monotonic
from threading import Event, Lock, Thread

from arbitrage import BalanceSnapshot, Evidence, Leg, ZERO, evaluate
from dex.netswap.config import M_USDC, Settings, NATIVE_SCALE, STABLE_SCALE
from dex.netswap.client import NetSwap
from dex.saucerswap.rpc import RpcError, TransportError, failure_reason
from execution_journal import ExecutionJournal, execution_ownership
from balance_manager import startup_admitted
from kucoin.client import FeePolicy, price_side
from kucoin.transport import Unavailable
from logging_utils import MetisCycleLog, worker_logging
from main_bot import _metis_worker, _market
from metis_simulation import IntegratedMetisWorker
from network_read import read_budget
from paper_trading import PaperLedger, read_balances
from workers import reload_values


@dataclass(frozen=True)
class ServiceSettings(Settings):
    usdc: Settings | None = None
    retry_interval: int = 5
    mode: str = "Dry-Run"


def config(path, *, allow_held=False):
    raw = json.loads(path.read_text())
    if not isinstance(raw, dict):
        raise ValueError("configuration must be a JSON object")
    if raw.get("mode") != "Dry-Run" and not (allow_held and raw.get("mode") == "Normal"):
        raise ValueError("Normal on hold pending reconciliation, authorization")
    allowed = {"mode", "amount", "interval", "retry_interval", "balance_interval", "profit_threshold",
               "max_loss", "second_leg_retries", "enabled", "usdc"}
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
    values = {"interval": 5, **reload_values(raw)}
    base = Settings(quote_validity=10, **values)
    second = None
    if usdc is not None:
        controls = {"amount": Decimal("50"), "profit_threshold": Decimal("0.15"), "enabled": True}
        second = replace(base, **(controls | reload_values(usdc)))
    return ServiceSettings(**vars(base), usdc=second, retry_interval=retry, mode=mode), retry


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
    reason = failure_reason(error)
    if isinstance(error, (RpcError, Unavailable)):
        # Map known failures to fixed categories without echoing any exception arguments.
        message = str(error).lower()
        for keyword, category in (("timeout", "timeout"), ("expired", "expired observation"),
                                  ("429", "rate limited"), ("dns", "DNS resolution failed"),
                                  ("tls", "TLS failure"), ("reorg", "block reorganized"),
                                  ("depth", "insufficient depth"), ("credential", "credentials unavailable"),
                                  ("chain", "check chain ID"), ("rest", "REST request failed")):
            if keyword in message:
                reason = category
                break
    return f"{stage}: {type(error).__name__} ({reason})"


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

    def run(self, stop, read, interval, retry, log, stage):
        while not stop.is_set():
            self.until = 0
            self.wake.clear()
            if stop.is_set():
                break
            due = self.clock() + interval
            try:
                read()
                if self.clock() >= due:
                    raise TimeoutError("balance frame expired during read")
                self.until = due
                delay = max(0, due - self.clock())
            except (ValueError, RuntimeError, OSError, ArithmeticError, KeyError, TypeError, sqlite3.Error) as error:
                if not stop.is_set():
                    detail = (f"{stage}: expired balance frame during refresh" if self.clock() >= due
                              else diagnostic(stage, error))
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
        inventory = self.ledger.inventory()
        now = self.clock()
        expires = now + self.dex.settings.balance_interval
        frames = {venue: BalanceSnapshot(amounts, now, expires) for venue, amounts in inventory.items()}
        self.frame = set(self.routes), frames, expires

    def refresh(self):
        with self.frame_lock:
            self._publish_inventory()

    def diagnose(self, dex, market):
        prior, self.observed = self.observed, None
        with read_budget(5):
            dex.connect()
            block, anchor = dex._head()
            real = {}
            for stable, route in self.routes.items():
                reader = NetSwap(dex.rpc, dex.deployment, route.settings, stable_token=route.stable_token)
                real[stable] = reader.balances(self.wallet, block)
            if dex._hash(block) != anchor:
                raise RpcError("balance block reorganized")
            exchange = market.balances(refresh=True) if market.rest.credentials else None
        if prior is not None and prior != (real, exchange):
            self.logger.warning("Real balances or allowances changed (diagnostic only)")
        self.observed = real, exchange
        self.logger.info("Real wallet diagnostics refreshed for %d routes; KuCoin balances %s",
                         len(real), "observed" if exchange is not None else "disabled")

    def quotes(self):
        observed = {}
        for stable, dex in self.routes.items():
            try:
                cached = self.snapshots.get(stable)
                quote = cached.dex if cached and self.clock() < cached.expires else dex.observe_market()
                dex.require_current(quote)
                observed[stable] = quote
            except TransportError:
                raise
            except RpcError as error:
                self.logger.warning("%s buy/sell unavailable: %s", stable, diagnostic("route quote", error))
        if not observed:
            self.snapshots = {}
            return {}
        metadata = self.market.symbol(self.symbol)
        book = self.market.snapshot(self.symbol)
        snapshots = {}
        for stable, quote in observed.items():
            expires = min(quote.expires, book.expires)
            if self.clock() >= expires:
                continue
            cached = self.snapshots.get(stable)
            snapshots[stable] = (cached if cached and cached.dex is quote and cached.book is book
                                 else Snapshot(quote, book, metadata, expires))
        self.snapshots = snapshots
        return snapshots

    def dex_leg(self, stable, quote, side):
        dex = self.routes[stable]
        intent = dex.prepare(side.upper(), quote, self.wallet)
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
                        self.logger.warning("METIS/%s %s exact-size depth unavailable: %s", stable, side, diagnostic("depth or route", error))
                        continue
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
                        continue
                    self.logger.debug("Exact-volume KuCoin %s amount=%s gross=%s fee=%s", other, market.target,
                                     market.gross, market.observed_cost)
                    leg = self.dex_leg(stable, snap.dex, side)
                    buy, sell = (leg, market) if side == "buy" else (market, leg)
                    if self.clock() >= min(buy.expires, sell.expires):
                        continue
                    result = evaluate(buy, sell, frame[1], dex.settings.profit_threshold, clock=self.clock)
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
                    if result.estimated_above_threshold and result.funding == "sufficient":
                        if report is not None:
                            report.eligible.add((stable, side))
                        candidates.append((result.estimated_profit, stable, side, buy, sell, result))
                except (TransportError, OSError, Unavailable):
                    # An unavailable shared RPC or exchange invalidates the batch.
                    raise
                except (ValueError, KeyError, TypeError, ArithmeticError, RpcError) as error:
                    self.logger.warning("METIS/%s %s blocked (%s)", stable, side, diagnostic("depth or route", error))
        return sorted(candidates, key=lambda row: row[0], reverse=True)

    def assess(self, stop):
        with self.cycle_lock:
            report = MetisCycleLog(self.logger, {s: dex.settings.amount for s, dex in self.routes.items()})
            try:
                self._assess(stop, report)
            except Exception:
                report.incomplete = True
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
            except Unavailable as error:
                self.logger.warning("Shared market observation unavailable: %s", diagnostic("market", error))
                return
            for _, stable, side, buy, sell, result in candidates:
                dex, snap = self.routes[stable], snapshots[stable]
                try:
                    dex.require_current(snap.dex)
                except TransportError:
                    raise
                except RpcError as error:
                    self.logger.warning("Quote discarded: %s", diagnostic("final freshness check", error))
                    continue
                deadline = min(snap.expires, frame[2], buy.expires, sell.expires)

                def admitted():
                    return (not stop.is_set() and self.clock() < deadline and
                            self.market.current_book(self.symbol, snap.book))

                with self.frame_lock:
                    if self.frame is not frame or not admitted():
                        continue
                    route = "METIS" if stable == "m.USDT" else "METIS/m.USDC"
                    status = self.ledger.trade(route, side, buy, sell, result, dex.settings.profit_threshold,
                                               self.clock, admitted=admitted, allow_reset=False)
                self.trades.info("Dry-Run METIS/%s %s/%s/%s amount=%s %s costs=%s,%s estimated net USDT=%s",
                                 stable, snap.dex.block_hash, snap.book.exchange_ms, side, buy.target, status,
                                 buy.asset_costs, sell.asset_costs, result.estimated_profit)
                if status == "filled_dry_run":
                    filled.add(stable)
                    self.refresh()
                    self.timer.request()
                    with self.frame_lock:
                        frame = self.frame
                    break
            else:
                return


@contextmanager
def service_ownership(state):
    fd = os.open(state, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def reconciled_history(manifest):
    journal = ExecutionJournal(json.loads(manifest.read_text()), read_only=True)
    if not startup_admitted(journal.inspect) or journal.open() or not journal.settlement_history_complete():
        raise ValueError("unresolved or unverified execution history")
    return journal


def serve(settings_path, state, stop, *, ownership=lambda: False):
    settings, retry = config(settings_path, allow_held=True)
    if settings.mode == "Normal":
        from metis_normal import serve_normal
        return serve_normal(settings_path, settings, state, stop, ownership)
    manifest = settings_path.with_name("journals.json")
    if manifest.exists():
        reconciled_history(manifest)
    log, trades = worker_logging("METIS", state / "logs", chain_id=1088)
    base = _metis_worker(log)
    market = _market(False)
    base.dex.settings = settings
    market.settings = replace(market.settings, freshness=10, balance_interval=settings.balance_interval)
    ledger = PaperLedger(state / "paper.sqlite3", read_balances(settings_path.with_name("balances.json")),
                         new_session=True)
    worker = MissionWorker(base.dex, base.wallet, market, ledger, trades, log)
    # Diagnostic RPC has its own single-flight transport, independent of price reads.
    diagnostic_dex, diagnostic_market = _metis_worker(log).dex, _market(True)

    def observe():
        with read_budget(5, stop):
            worker.diagnose(diagnostic_dex, diagnostic_market)

    thread = Thread(target=worker.timer.run, args=(stop, observe, settings.balance_interval, retry,
                    log, "Optional balance diagnostic; SQLite inventory remains active"))
    thread.start()
    try:
        while not stop.is_set():
            delay = retry
            stage = "Configuration reload: check service.json"
            try:
                updated, retry = config(settings_path)
                updated = replace(updated, balance_interval=settings.balance_interval)
                if updated != worker.dex.settings:
                    worker.configure(updated)
                    worker.timer.request()
                stage = "Paper balance frame: check SQLite inventory"
                if worker.frame is None:
                    worker.refresh()
                stage = "Quote cycle"
                with read_budget(30, stop):
                    worker.assess(stop)
                delay = updated.interval
            except (ValueError, OSError, RpcError, Unavailable, sqlite3.Error, KeyError, TypeError) as error:
                worker.snapshots.clear()
                if isinstance(error, sqlite3.Error):
                    stage = "Paper balance frame: check SQLite permissions"
                log.error("%s; retry in %ss", diagnostic(stage, error), retry)
            stop.wait(delay)
    finally:
        stop.set()
        worker.timer.request()
        thread.join()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=Path("/etc/metis-bot/service.json"))
    parser.add_argument("--state", type=Path, default=Path("/var/lib/metis-bot"))
    options = parser.parse_args()
    stop = Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    stage = "State directory or shared host lock: check tmpfiles and service group"
    try:
        with service_ownership(options.state), execution_ownership() as ownership:
            stage = "Service startup: check mode, authorization, configuration and journal permissions"
            serve(options.config, options.state, stop, ownership=ownership)
    except (ValueError, RuntimeError, OSError, ArithmeticError, KeyError, TypeError, sqlite3.Error) as error:
        raise SystemExit(diagnostic(stage, error)) from None


if __name__ == "__main__":
    main()
