"""METIS Simulation lifecycle over the shared Worker scheduler."""

from decimal import Decimal
from time import monotonic

from dex.saucerswap.config import address
from dex.saucerswap.execution import Status
from dex.saucerswap.opportunity import Opportunity
from dex.saucerswap.rpc import RpcError
from workers import Cycle, HbarWorker

from .config import STABLE_SCALE
from .execution import plan_trade


class MetisWorker(HbarWorker):
    def __init__(self, dex, wallet, *, market_quote=None, observation=None,
                 reservations=None, execution=None, clock=monotonic, logger=None):
        super().__init__(dex, wallet, market_quote=market_quote, clock=clock, logger=logger)
        if execution and (execution.dex is not dex or execution.wallet != address(wallet)):
            raise ValueError("execution state belongs to another Worker")
        self.observation, self.reservations, self.execution = observation, reservations, execution

    def _candidate(self, changes):
        if changes.get("mode", "Simulation") != "Simulation":
            raise RpcError("METIS Normal is disabled")
        return super()._candidate(changes)

    def _pending(self):
        return self.execution and self.execution.pending()

    def tick(self):
        with self._lock:
            if self._pending():
                result = self.execution.reconcile()
                if result and result != Status.UNKNOWN:
                    self._refresh()
                return Cycle(receipt=result)
            if self.mode != "Simulation":
                raise RpcError("METIS Normal is disabled")
            return super().tick()

    def _refresh(self):
        self._balances = self.dex.balances(self.wallet)
        self._balance_at = self.clock()
        if self.logger:
            self.logger.info("Wallet %s balances METIS_wei=%d m.USDT_atomic=%d",
                             self.wallet, self._balances.native, self._balances.stable)

    def _market_for(self, quote):
        return self.market_quote(quote.amount) if self.market_quote else None

    def _evaluate(self, quote, market):
        if market is None or self.observation is None or self.reservations is None:
            return ()
        if self.mode != "Simulation":
            raise RpcError("METIS Normal is disabled")
        balances = self.dex.balances(self.wallet, quote.block)
        nonce = self.observation.nonce(self.wallet, quote)
        opportunities = []
        for side in ("BUY", "SELL"):
            if not self.reservations.available(side, quote.amount):
                continue
            try:
                plan = plan_trade(self.dex, side, quote, self.wallet, balances, market,
                                  self.observation.estimate, nonce)
            except RpcError:
                continue
            if plan.profit > self.dex.settings.profit_threshold:
                intent = plan.steps[-1][0]
                opportunities.append(Opportunity(
                    side, quote.amount, Decimal(intent.limit) / STABLE_SCALE,
                    Decimal(quote.stable_fee(plan.maximum)) / STABLE_SCALE,
                    plan.profit, plan.expires,
                ))
        return tuple(opportunities)
