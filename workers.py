"""Fixed-volume Worker lifecycle and explicit reload boundary."""

from dataclasses import dataclass, replace
from decimal import Decimal
from threading import Lock, RLock
from time import monotonic

from config import address
from arbitrage import Opportunity
from network_read import RpcError, TransportError, read_budget


RELOADABLE = frozenset({"amount", "profit_threshold", "interval", "enabled", "log_level", "mode",
                        "max_loss", "second_leg_retries"})


@dataclass(frozen=True)
class Cycle:
    quote: object = None
    opportunities: tuple[Opportunity, ...] = ()
    receipt: object = None


class Worker:
    def __init__(self, dex, wallet, *, market_quote=None, clock=monotonic, logger=None):
        self.dex = dex
        self.wallet = address(wallet)
        self.market_quote = market_quote
        self.clock = clock
        self.logger = logger
        self.mode = "Simulation"
        self._connected = False
        self._balances = None
        self._balance_at = None
        self._queued = None
        self._lock = RLock()
        self._reload_lock = Lock()
        self._requested_reload = None

    def _pending(self):
        return False

    def control(self, command, changes):
        """Apply an explicit RELOAD, or defer it while a transaction is unresolved."""
        if command != "RELOAD" or not isinstance(changes, dict) or set(changes) - RELOADABLE:
            raise ValueError("invalid RELOAD or restart-only setting")
        with self._lock:
            candidate, mode = self._candidate(changes)
            if self._pending():
                self._queued = dict(changes)
                return "DEFERRED"
            self._apply(candidate, mode)
            self._queued = None
            return "APPLIED"

    def request_reload(self, changes):
        """Queue controls for validation and application by this Worker's thread."""
        with self._reload_lock:
            self._requested_reload = dict(changes)

    def _apply_requested_reload(self):
        with self._reload_lock:
            changes, self._requested_reload = self._requested_reload, None
        if changes is not None:
            try:
                self.control("RELOAD", changes)
            except (ValueError, RuntimeError, TypeError):
                if self.logger:
                    self.logger.error("Invalid Worker RELOAD configuration")

    def _candidate(self, changes):
        mode = changes.get("mode", self.mode)
        if mode not in ("Simulation", "Normal"):
            raise ValueError("invalid Worker mode")
        if mode == "Normal":
            raise RpcError("Normal unavailable in the read-only Worker")
        return replace(self.dex.settings, **{key: value for key, value in changes.items() if key != "mode"}), mode

    def _apply(self, settings, mode):
        self.dex.settings, self.mode = settings, mode
        for log in (self.logger, self.dex.logger):
            if log:
                log.setLevel(settings.log_level)

    def tick(self):
        with self._lock:
            if self._queued is not None:
                changes, self._queued = self._queued, None
                self._apply(*self._candidate(changes))
            if not self.dex.settings.enabled:
                return Cycle()
            try:
                return self._cycle()
            except RpcError:
                self._connected = False
                raise

    def _cycle(self):
        if not self._connected:
            self.dex.connect()
            self._refresh()
            self._connected = True
        elif self.clock() - self._balance_at >= self.dex.settings.balance_interval:
            self._refresh()

        if self.logger:
            self.logger.info("Quote cycle started (%s)", self.mode)
        try:
            quote = self.dex.quote()
            market = self._market_for(quote)
            opportunities = self._evaluate(quote, market)
            if self.logger:
                self.logger.info("Fee-aware opportunities: %s", opportunities or "none")
            return Cycle(quote, opportunities)
        finally:
            if self.logger:
                self.logger.info("Quote cycle finished")

    def run(self, stop):
        """Start-to-start pacing without back-to-back catch-up cycles."""
        while not stop.is_set():
            self._apply_requested_reload()
            started = self.clock()
            try:
                # Keep authorized drain timing independent of the public read budget.
                if self.mode == "Simulation" and not getattr(self, "execution", None):
                    with read_budget(float("inf"), stop):
                        self.tick()
                else:
                    self.tick()
            except (RpcError, OSError, ValueError) as error:
                if self.logger and not stop.is_set():
                    detail = str(error) if isinstance(error, TransportError) else "read or validation failed"
                    self.logger.warning("Worker cycle unavailable (%s); retrying on the next interval", detail)
            elapsed = self.clock() - started
            stop.wait(self.dex.settings.interval if elapsed >= self.dex.settings.interval
                      else self.dex.settings.interval - elapsed)


def reload_values(raw):
    """Parse runtime controls from owner-managed JSON; monetary fields use strings."""
    if not isinstance(raw, dict):
        raise ValueError("Worker reload expects a JSON object")
    values = dict(raw)
    for name in ("amount", "profit_threshold", "max_loss"):
        if name in values:
            if not isinstance(values[name], str):
                raise ValueError("monetary settings must be decimal strings")
            try:
                values[name] = Decimal(values[name])
            except ArithmeticError:
                raise ValueError("invalid monetary setting") from None
    return values
