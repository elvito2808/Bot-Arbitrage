"""Owner-operated METIS Dry-Run service. All venue transports are read-only."""
import argparse
from contextlib import contextmanager
import fcntl
import os
from dataclasses import dataclass, replace
from decimal import Decimal
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
import signal
from threading import Event, Lock, Thread
from time import time

from arbitrage import BalanceSnapshot, Evidence, Leg, ZERO, evaluate
from dex.netswap.config import M_USDC, Settings, NATIVE_SCALE, STABLE_SCALE
from dex.netswap.client import NetSwap
from dex.saucerswap.rpc import RpcError, TransportError
from execution_journal import ExecutionJournal, execution_ownership
from balance_manager import startup_admitted
from kucoin.client import FeePolicy, price_side
from kucoin.transport import Unavailable
from logging_utils import worker_logging
from main_bot import _metis_worker, _market
from metis_paper_gas import PaperGas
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
        raise ValueError("Normal on hold pending reconciliation, provider evidence and authorization")
    allowed = {"mode", "amount", "interval", "retry_interval", "balance_interval", "profit_threshold",
               "max_loss", "second_leg_retries", "enabled", "usdc"}
    if raw.keys() - allowed:
        raise ValueError("unknown service setting")
    retry = raw.pop("retry_interval", 5)
    if type(retry) is not int or retry < 1:
        raise ValueError("invalid retry interval")
    mode = raw.pop("mode")
    usdc = raw.pop("usdc", None)
    if usdc is not None and (not isinstance(usdc, dict) or usdc.keys() - {"amount", "enabled", "profit_threshold"}):
        raise ValueError("invalid usdc settings")
    values = {"interval": 5, "balance_interval": 30, **reload_values(raw)}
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


class MissionWorker(IntegratedMetisWorker):
    def __init__(self, dex, wallet, market, ledger, trades, logger, fee_policy):
        super().__init__(dex, wallet, market, logger=logger)
        self.ledger, self.trades, self.fee_policy = ledger, trades, fee_policy
        self.gas = PaperGas(fee_policy.with_name("paper-gas.json"))
        self.observed = None
        self.snapshots = {}
        self.refresh_lock = Lock()
        self.frame_lock = Lock()
        self.frame = None

        self.configure(dex.settings)

    def configure(self, settings):
        with self.refresh_lock:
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

    def refresh(self):
        with self.refresh_lock:
            try:
                start = self.clock()
                self.dex.connect()
                self.market.symbol(self.symbol)
                try:
                    with read_budget(2):
                        exchange = self.market.balances(refresh=True)
                        block, anchor = self.dex._head()
                        real = {stable: dex.balances(self.wallet, block) for stable, dex in self.routes.items()}
                        if self.dex._hash(block) != anchor:
                            raise RpcError("balance block reorganized")
                    if self.observed != (real, exchange):
                        self.logger.warning("Observed real balances/allowances (diagnostic only): %s %s", real, exchange)
                    self.observed = real, exchange
                except (OSError, RpcError, Unavailable, ValueError):
                    self.observed = None
                    self.logger.warning("Real account observation unavailable; paper inventory is independent")
                expires = self.clock() + self.dex.settings.balance_interval
                frames = {venue: BalanceSnapshot(amounts, start, expires)
                          for venue, amounts in self.ledger.inventory().items()}
                with self.frame_lock:
                    self.frame = set(self.routes), frames, expires
            except Exception:
                with self.frame_lock:
                    self.frame = None
                raise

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
                self.logger.warning("%s buy/sell unavailable: %s", stable, error)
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
        fee, provenance, fee_expiry = self.gas.estimate(dex, quote, intent, self.wallet)
        native = Decimal(fee) / NATIVE_SCALE
        if native > dex.settings.fee_cap:
            raise RpcError("Metis network fee estimate exceeds configured cap")
        required = (("METIS", dex.settings.reserve + native + Decimal(intent.value) / NATIVE_SCALE),)
        limit = Decimal(intent.limit) / STABLE_SCALE
        if side == "buy":
            required += ((stable, limit),)
        amount = self._amount(quote)
        gross = Decimal(quote.buy if side == "buy" else quote.sell) / STABLE_SCALE
        return Leg(self.venue, self.base, stable, side, amount, amount, gross, limit,
                   Decimal(quote.stable_fee(fee)) / STABLE_SCALE, ZERO, None, None, required,
                   "NetSwap router", quote.received, min(quote.expires, fee_expiry), Evidence.INDICATIVE,
                   notes=(provenance, "simulated swap allowance and nonce",), embedded=("pool fee and price impact",),
                   source_timestamp=quote.block_hash, bound_available=False, asset_costs=(("METIS", native),))

    def market_leg(self, snap, side, amount):
        # The independently reviewed policy is scoped to the read-only account key.
        # Only the Classic Spot quote-currency, ceiling-rounded case is supported.
        policy = json.loads(self.fee_policy.read_text())
        key = self.market.rest.credentials.key
        until = policy.get("expires_unix") if isinstance(policy, dict) else None
        observed, wall = self.clock(), time()
        if (type(until) not in (int, float) or not isfinite(until) or until <= wall
                or policy.get("api_key_sha256") != sha256(key.encode()).hexdigest()
                or policy.get("symbol") != self.symbol or policy.get("fee_currency") != "quote"
                or policy.get("ceiling_rounding") is not True or policy.get("tax_free") is not True
                or policy.get("discount_disabled") is not True):
            raise Unavailable("account fee policy unavailable")
        self.fee_policies[side] = FeePolicy("quote")
        self.verified_account_fees = True
        rate = self.market.taker_rate(self.symbol, side)
        self.market.settings = replace(self.market.settings, fee=rate)
        try:
            leg = self._market_leg(snap.metadata, snap.book, side, amount)
        except Unavailable as error:
            raise RpcError("exact-volume depth or FOK bounds unavailable") from error
        return replace(leg, expires=min(leg.expires, observed + (until - wall)))

    def candidates(self, snapshots, frame, filled, market_legs):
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
                        self.logger.warning("METIS/%s %s exact-size depth unavailable: %s", stable, side, error)
                        continue
                    self.logger.info("Paper quote METIS/%s %s size=%s DEX buy/sell=%s/%s "
                                     "KuCoin depth gross=%s before fees", stable, side, dex.settings.amount,
                                     snap.dex.buy_price, snap.dex.sell_price, gross_book.gross)
                    key = (other, dex.settings.amount)
                    if key not in market_legs:
                        try:
                            market_legs[key] = self.market_leg(snap, other, dex.settings.amount)
                        except (Unavailable, FileNotFoundError) as error:
                            self.logger.warning("Account fee evidence unavailable for %s: %s", other, type(error).__name__)
                            market_legs[key] = None
                    market = market_legs[key]
                    if market is None:
                        continue
                    self.logger.info("Exact-volume KuCoin %s amount=%s gross=%s fee=%s", other, market.target,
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
                    self.logger.info("METIS/%s %s amount=%s gross_buy=%s gross_sell=%s gross_spread=%s "
                                     "pool_fee_and_rounding=%s price_impact=%s fee_per_1000=%s KuCoin_fee=%s "
                                     "estimated_gas=%s pre_gas=%s post_gas=%s funding=%s reasons=%s (1:1 estimate)",
                                     stable, side, leg.target, buy.gross, sell.gross, gross, abs(leg.gross - no_fee),
                                     abs(no_fee - spot), q.fee_rate, market.observed_cost, leg.observed_cost,
                                     pre_gas, result.estimated_profit, result.funding, result.reasons)
                    if result.estimated_above_threshold and result.funding == "sufficient":
                        candidates.append((result.estimated_profit, stable, side, buy, sell, result))
                except (TransportError, OSError, Unavailable):
                    # An unavailable shared RPC, account fee policy or exchange invalidates the batch.
                    raise
                except (ValueError, KeyError, TypeError, ArithmeticError, RpcError) as error:
                    self.logger.warning("METIS/%s %s blocked (%s)", stable, side, error)
        return sorted(candidates, key=lambda row: row[0], reverse=True)

    def assess(self, stop):
        with self.frame_lock:
            frame = self.frame
        if not frame or self.clock() >= frame[2]:
            raise Unavailable("balance refresh required")
        snapshots = self.quotes()
        filled = set()
        market_legs = {}
        while snapshots.keys() - filled and not stop.is_set():
            if frame is None or self.clock() >= frame[2]:
                return
            try:
                candidates = self.candidates(snapshots, frame, filled, market_legs)
            except Unavailable as error:
                self.logger.warning("Shared market observation unavailable: %s", error)
                return
            for _, stable, side, buy, sell, result in candidates:
                dex, snap = self.routes[stable], snapshots[stable]
                try:
                    dex.require_current(snap.dex)
                except TransportError:
                    raise
                except RpcError:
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


def serve(settings_path, state, stop, *, ownership=lambda: False, site_factory=None):
    settings, retry = config(settings_path, allow_held=True)
    if settings.mode == "Normal":
        from metis_normal import serve_normal
        return serve_normal(settings_path, settings, state, stop, ownership, site_factory=site_factory)
    manifest = settings_path.with_name("journals.json")
    if manifest.exists():
        reconciled_history(manifest)
    log, trades = worker_logging("METIS", state / "logs", chain_id=1088)
    base = _metis_worker(log)
    market = _market(True)
    if market.rest.credentials is None:
        raise ValueError("read-only KuCoin credentials required")
    base.dex.settings = settings
    market.settings = replace(market.settings, freshness=10, balance_interval=settings.balance_interval)
    ledger = PaperLedger(state / "paper.sqlite3", read_balances(settings_path.with_name("balances.json")),
                         new_session=True)
    worker = MissionWorker(base.dex, base.wallet, market, ledger, trades, log,
                           settings_path.with_name("account-fees.json"))
    ready = Event()

    def refresh_loop():
        while not stop.is_set():
            delay = settings.balance_interval
            try:
                with read_budget(30, stop):
                    worker.refresh()
                ready.set()
            except (ValueError, OSError, RpcError, Unavailable):
                ready.clear()
                log.error("METIS or KuCoin balance refresh unavailable")
                delay = retry
            stop.wait(delay)

    thread = Thread(target=refresh_loop)
    thread.start()
    try:
        while not stop.is_set():
            delay = retry
            try:
                updated, retry = config(settings_path)
                updated = replace(updated, balance_interval=settings.balance_interval)
                if updated != worker.dex.settings:
                    worker.configure(updated)
                    with read_budget(30, stop):
                        worker.refresh()
                if ready.is_set():
                    with read_budget(30, stop):
                        worker.assess(stop)
                    delay = updated.interval
            except (ValueError, OSError, RpcError, Unavailable):
                worker.snapshots.clear()
                log.error("Cycle blocked by configuration or unavailable observation")
            stop.wait(delay)
    finally:
        stop.set()
        thread.join()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=Path("/etc/metis-bot/service.json"))
    parser.add_argument("--state", type=Path, default=Path("/var/lib/metis-bot"))
    options = parser.parse_args()
    stop = Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    with service_ownership(options.state), execution_ownership() as ownership:
        serve(options.config, options.state, stop, ownership=ownership)


if __name__ == "__main__":
    main()
