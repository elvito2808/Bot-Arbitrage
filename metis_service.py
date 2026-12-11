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
from dex.netswap.config import Settings, NATIVE_SCALE, STABLE_SCALE
from dex.saucerswap.rpc import RpcError
from execution_journal import ExecutionJournal, execution_ownership
from balance_manager import startup_admitted
from kucoin.client import FeePolicy
from kucoin.transport import Unavailable
from logging_utils import worker_logging
from main_bot import _metis_worker, _market
from metis_simulation import IntegratedMetisWorker
from network_read import read_budget
from paper_trading import PaperLedger, read_balances
from workers import reload_values


def config(path, *, allow_held=False):
    raw = json.loads(path.read_text())
    if not isinstance(raw, dict):
        raise ValueError("configuration must be a JSON object")
    if raw.get("mode") != "Dry-Run" and not (allow_held and raw.get("mode") == "Normal"):
        raise ValueError("Normal on hold pending reconciliation, provider evidence and authorization")
    allowed = {"mode", "amount", "interval", "retry_interval", "balance_interval", "profit_threshold",
               "max_loss", "second_leg_retries"}
    if raw.keys() - allowed:
        raise ValueError("unknown service setting")
    retry = raw.pop("retry_interval", 5)
    if type(retry) is not int or retry < 1:
        raise ValueError("invalid retry interval")
    raw.pop("mode")
    values = {"interval": 5, "balance_interval": 30, **reload_values(raw)}
    return Settings(quote_validity=10, **values), retry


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
        self.snapshot = None
        self.refresh_lock = Lock()
        self.frame_lock = Lock()
        self.frame = None

    def refresh(self):
        with self.refresh_lock:
            try:
                start = self.clock()
                self.dex.connect()
                self.market.symbol(self.symbol)
                balance = self.dex.balances(self.wallet)
                exchange = {k: v.available for k, v in self.market.balances(refresh=True).items()}
                expires = start + self.dex.settings.balance_interval
                frames = {self.venue: BalanceSnapshot({"METIS": Decimal(balance.native) / NATIVE_SCALE,
                          "m.USDT": Decimal(balance.stable) / STABLE_SCALE}, start, expires),
                          "KuCoin": BalanceSnapshot(exchange, start, expires)}
                with self.frame_lock:
                    if self.frame and (balance, exchange) != (self.frame[0], self.frame[1]["KuCoin"].available):
                        self.logger.warning("External change during Dry-Run: NetSwap %s -> %s; KuCoin %s -> %s",
                                            self.frame[0], balance, self.frame[1]["KuCoin"].available, exchange)
                    self.frame = balance, frames, expires
            except Exception:
                with self.frame_lock:
                    self.frame = None
                raise

    def quotes(self):
        now = self.clock()
        cached = self.snapshot
        if cached and now < cached.expires and self.market.snapshot(self.symbol) is cached.book:
            self.dex.require_current(cached.dex)
            return cached
        quote = self.dex.observe_market()
        metadata = self.market.symbol(self.symbol)
        book = self.market.snapshot(self.symbol)
        self.dex.require_current(quote)
        expires = min(quote.expires, book.expires, now + 10)
        if self.clock() >= expires:
            raise RpcError("paired quote expired")
        self.snapshot = Snapshot(quote, book, metadata, expires)
        return self.snapshot

    def dex_leg(self, quote, side, balance):
        intent = self.dex.prepare(side.upper(), quote, self.wallet)
        if side == "buy" and not intent.limit <= balance.allowance <= self.dex.settings.allowance_cap * STABLE_SCALE:
            raise RpcError("m.USDT allowance outside buy limits")
        nonce, pending = self.dex.observe_nonce(self.wallet, quote)
        if nonce != pending:
            raise RpcError("unresolved wallet nonce")
        fee, _ = self.dex.estimate_network_fee(intent, quote, self.wallet, nonce)
        native = Decimal(fee) / NATIVE_SCALE
        if native > self.dex.settings.fee_cap:
            raise RpcError("Metis network fee estimate exceeds configured cap")
        required = (("METIS", self.dex.settings.reserve + native + Decimal(intent.value) / NATIVE_SCALE),)
        limit = Decimal(intent.limit) / STABLE_SCALE
        if side == "buy":
            required += (("m.USDT", limit),)
        amount = self._amount(quote)
        gross = Decimal(quote.buy if side == "buy" else quote.sell) / STABLE_SCALE
        return Leg(self.venue, self.base, "m.USDT", side, amount, amount, gross, limit,
                   Decimal(quote.stable_fee(fee)) / STABLE_SCALE, ZERO, None, None, required,
                   "NetSwap router", quote.received, quote.expires, Evidence.INDICATIVE,
                   notes=("Dry-Run observed network fee estimate",), embedded=("pool fee and price impact",),
                   source_timestamp=quote.block_hash, bound_available=False, asset_costs=(("METIS", native),))

    def market_leg(self, snap, side):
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
        leg = self._market_leg(snap.metadata, snap.book, side, self.dex.settings.amount)
        return replace(leg, expires=min(leg.expires, observed + (until - wall)))

    def assess(self, stop):
        with self.frame_lock:
            frame = self.frame
        if not frame or self.clock() >= frame[2]:
            raise Unavailable("balance refresh required")
        snap = self.quotes()
        candidates = []
        for side, other in (("buy", "sell"), ("sell", "buy")):
            try:
                dex = self.dex_leg(snap.dex, side, frame[0])
                market = self.market_leg(snap, other)
                buy, sell = (dex, market) if side == "buy" else (market, dex)
                result = evaluate(buy, sell, frame[1], self.dex.settings.profit_threshold, clock=self.clock)
                self.logger.info("Dry-Run NetSwap %s estimated net USDT=%s funding=%s %s",
                                 side, result.estimated_profit, result.funding, result.reasons)
                if result.estimated_above_threshold and result.funding == "sufficient":
                    candidates.append((result.estimated_profit, side, buy, sell, result))
            except (ValueError, KeyError, TypeError, ArithmeticError, OSError, RpcError, Unavailable) as error:
                reason = str(error) if isinstance(error, (RpcError, Unavailable)) else type(error).__name__
                self.logger.warning("NetSwap %s blocked (%s)", side, reason)
        for _, side, buy, sell, result in sorted(candidates, reverse=True):
            self.dex.require_current(snap.dex)
            if self.market.snapshot(self.symbol) is not snap.book:
                return
            with self.frame_lock:
                if stop.is_set() or self.frame is not frame or self.clock() >= min(snap.expires, frame[2]):
                    return
                status = self.ledger.trade("METIS", side, buy, sell, result, self.dex.settings.profit_threshold,
                                           self.clock, admitted=lambda: not stop.is_set() and
                                           self.clock() < min(snap.expires, frame[2]))
            self.trades.info("Dry-Run %s/%s/%s %s %s costs=%s,%s estimated net USDT=%s",
                             snap.dex.block_hash, snap.book.exchange_ms, side, buy.target, status,
                             buy.asset_costs, sell.asset_costs, result.estimated_profit)
            if status == "filled_dry_run":
                self.refresh()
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


def serve(settings_path, state, stop):
    settings, retry = config(settings_path)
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
                    worker.dex.settings = updated
                    worker.snapshot = None
                if ready.is_set():
                    with read_budget(30, stop):
                        worker.assess(stop)
                    delay = updated.interval
            except (ValueError, OSError, RpcError, Unavailable):
                worker.snapshot = None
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
    with service_ownership(options.state), execution_ownership():
        serve(options.config, options.state, stop)


if __name__ == "__main__":
    main()
