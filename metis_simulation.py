"""Read-only exact-volume NetSwap and KuCoin Simulation."""

from decimal import Decimal

from arbitrage import Evidence, Leg, ZERO
from dex.netswap.client import ABI, Intent, NetSwapQuoteUnavailable, calldata
from dex.netswap.config import METIS, M_USDT, NATIVE_SCALE, ROUTER, STABLE_SCALE, native_units
from dex.netswap.execution import require_bounded_fee
from dex.saucerswap.config import atomic
from dex.saucerswap.rpc import RpcError, TransportError
from hbar_simulation import IntegratedSimulationWorker
from kucoin.transport import Unavailable
from network_read import read_budget


class IntegratedMetisWorker(IntegratedSimulationWorker):
    base, venue, symbol = "METIS", "NetSwap", "METIS-USDT"

    def __init__(self, dex, wallet, market, *, fee_observation=None, public_observation=False, **kwargs):
        super().__init__(dex, wallet, market, **kwargs)
        self.fee_observation = fee_observation
        self.public_observation = public_observation

    def _read_dex_balance(self):
        self.dex.connect()
        self._connected = True
        with read_budget(3):
            self._dex_balance = balance = self.dex.balances(self.wallet)
        if self.paper_fee_hashes:
            methods = {"buy": "swapTokensForExactMetis", "sell": "swapExactMetisForTokens"}
            self._refresh_paper_samples(
                router=ROUTER, methods=methods, abi=ABI,
                selector=lambda side: calldata(methods[side], *(
                    (0, 0, [], self.wallet, 0) if side == "buy" else (0, [], self.wallet, 0)))[:4],
                route={"buy": (M_USDT, METIS), "sell": (METIS, M_USDT)}, path_index={"buy": 2, "sell": 1},
                finalized=self.dex.finalized_transaction,
            )
        return {"METIS": Decimal(balance.native) / NATIVE_SCALE,
                "m.USDT": Decimal(balance.stable) / STABLE_SCALE}

    def _amount(self, quote):
        return Decimal(quote.amount) / NATIVE_SCALE

    def _connect_for_quote(self):
        if not self.public_observation:
            super()._connect_for_quote()

    def _read_quote(self):
        return self.dex.pool_quote() if self.public_observation else super()._read_quote()

    def _require_current(self, quote):
        if not self.public_observation:
            self.dex.require_current(quote)

    def _quote_failure(self, error):
        if isinstance(error, (NetSwapQuoteUnavailable, TransportError)):
            return str(error)
        return super()._quote_failure(error)

    def _fees(self, quote, intent, approval, allowance_known):
        if self.fee_observation is None or not allowance_known:
            return None
        provider = self.fee_observation
        try:
            nonce = provider.nonce(self.wallet, quote)
            if type(nonce) is not int or not 0 <= nonce < 2**64 - 2:
                return None
            steps = (approval, intent) if approval else (intent,)
            observed = maximum = 0
            for index, step in enumerate(steps):
                fee = provider.estimate(step, self.wallet, nonce + index, quote)
                require_bounded_fee(fee, step, self.wallet, nonce + index, quote,
                                    native_units(self.dex.settings.fee_cap))
                observed += fee.gas * fee.gas_price + fee.l1_estimate
                maximum += fee.maximum
            return observed, maximum
        except (RpcError, Unavailable, OSError, ValueError, TypeError):
            return None

    def _network_estimate(self, quote, intent, approval, allowance_known):
        if not self.public_observation or not allowance_known:
            return None, False
        try:
            if quote.block == "latest":
                quote = self.dex.anchor_fee_quote(quote)
            confirmed, pending = self.dex.observe_nonce(self.wallet, quote)
        except (RpcError, OSError):
            return None, False
        if confirmed != pending:
            return None, False
        steps = (approval, intent) if approval else (intent,)
        estimates = []
        for index, step in enumerate(steps):
            try:
                estimate = self.dex.estimate_network_fee(step, quote, self.wallet, confirmed + index)
            except (RpcError, OSError) as error:
                if self.logger:
                    self.logger.warning("NetSwap %s fee estimate unavailable (%s)",
                                        step.operation, self._quote_failure(error))
            else:
                estimates.append(estimate)
                if self.logger:
                    self.logger.debug("NetSwap %s total_estimate_wei=%d separate_l1_estimate_wei=%s",
                                      step.operation, *estimate)
        known = sum(total for total, _ in estimates) if estimates else None
        return known, len(estimates) == len(steps)

    def _dex_leg(self, quote, side):
        settings = self.dex.settings
        prepare = self.dex.prepare_observation if self.public_observation else self.dex.prepare
        intent = prepare(side.upper(), quote, self.wallet)
        buy = side == "buy"
        frame = self._snapshots.get(self.venue)
        balance = self._dex_balance if frame and self.clock() < frame.expires else None
        cap = atomic(settings.allowance_cap, STABLE_SCALE)
        unknown, blocks = [], []
        approval = None
        if buy:
            if intent.limit > cap or (balance and balance.allowance > cap):
                blocks.append("bounded m.USDT allowance policy exceeded")
            if balance is None:
                unknown.append("m.USDT allowance unavailable")
            elif balance.allowance < intent.limit:
                approval = Intent("APPROVE", M_USDT, calldata("approve", ROUTER, intent.limit),
                                  0, intent.limit, intent.deadline)
        fees = self._fees(quote, intent, approval, not buy or balance is not None)
        observed_cost = bounded_cost = ZERO
        maximum = 0
        bound_available = fees is not None or not self.public_observation
        estimate, complete = None, False
        known_insufficient = balance is not None and (
            balance.native == 0 or (buy and balance.stable < quote.buy)
            or (not buy and balance.native < intent.value)
        )
        if fees is None and not known_insufficient:
            with read_budget(min(1.2, max(0, quote.expires - self.clock() - 0.5))):
                estimate, complete = self._network_estimate(quote, intent, approval, not buy or balance is not None)
        reference = self._paper_fee_samples.get(side) if fees is None and not complete else None
        if reference is not None:
            estimate, samples = reference
            complete = True
        if complete:
            observed_cost = Decimal(quote.stable_fee(estimate)) / STABLE_SCALE
            evidence = Evidence.INDICATIVE
            notes = ("NetSwap read-only L1/L2 fee estimate; enforceable fee bound unavailable",)
            if reference is not None:
                notes = (f"Dry-Run swap fee uses {samples} historical Metis receipts; paper wallet starts ready",)
            unknown.append("complete METIS fee funding cannot be bounded")
        elif fees is None:
            evidence = Evidence.PARTIAL
            notes = ("NetSwap complete L1/L2 swap and prerequisite fee bounds unavailable",)
            if self.public_observation and known_insufficient:
                notes += ("NetSwap gas estimation skipped due to insufficient on-chain balance",)
            if estimate is not None:
                observed_cost = Decimal(quote.stable_fee(estimate)) / STABLE_SCALE
                notes += ("Partial subtotal includes the available Metis operation fee estimates",)
            unknown.append("complete METIS fee funding unknown")
        else:
            observed, maximum = fees
            observed_cost = Decimal(quote.stable_fee(observed)) / STABLE_SCALE
            bounded_cost = Decimal(quote.stable_fee(maximum)) / STABLE_SCALE
            evidence = Evidence.INDICATIVE
            notes = ("NetSwap L1/L2 estimated and bounded fees include required approval",)
        if self.public_observation and self.dex.deployment is None:
            notes += ("NetSwap deployed bytecode lacks independent corroboration",)
            unknown.append("independent deployment evidence unavailable")
        limit = Decimal(intent.limit) / STABLE_SCALE
        required = [("METIS", settings.reserve + Decimal(intent.value + maximum) / NATIVE_SCALE)]
        if buy:
            required.append(("m.USDT", limit))
        volume = self._amount(quote)
        return Leg(self.venue, self.base, "m.USDT", side, volume, volume,
                   Decimal(quote.buy if buy else quote.sell) / STABLE_SCALE,
                   limit, observed_cost, bounded_cost, None, None, tuple(required), "pool reserves" if self.public_observation else "Router",
                   quote.received, quote.expires, evidence, notes, ("pool fee and price impact",),
                   tuple(unknown), tuple(blocks), quote.block, bound_available,
                   (("METIS", Decimal(observed if fees is not None else estimate) / NATIVE_SCALE),)
                   if fees is not None or complete else None)
