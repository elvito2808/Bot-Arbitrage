"""Read-only exact-volume NetSwap and KuCoin Simulation."""

from dataclasses import replace
from decimal import Decimal

from arbitrage import Evidence, Leg, ZERO
from dex.netswap.client import ABI, PAPER_SLIPPAGE_BPS, Intent, NetSwapQuoteUnavailable, calldata
from dex.netswap.config import METIS, M_USDT, NATIVE_SCALE, ROUTER, STABLE_SCALE, Settings, native_units
from dex.netswap.execution import require_bounded_fee
from dex.saucerswap.client import ceil_div
from dex.saucerswap.config import atomic
from dex.saucerswap.rpc import RpcError, TransportError
from hbar_simulation import IntegratedSimulationWorker, SimulationCycle
from kucoin.transport import Unavailable
from network_read import read_budget
from workers import reload_values


class IntegratedMetisWorker(IntegratedSimulationWorker):
    base, venue, symbol = "METIS", "NetSwap", "METIS-USDT"

    def __init__(self, dex, wallet, market, *, fee_observation=None, public_observation=False, **kwargs):
        super().__init__(dex, wallet, market, **kwargs)
        self.fee_observation = fee_observation
        self.public_observation = public_observation

    def _refresh_periodic(self):
        if not self.public_observation:
            super()._refresh_periodic()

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

    def _pool_leg(self, quote, side, stable="m.USDT"):
        buy = side == "buy"
        gross = quote.buy if buy else quote.sell
        bps = 10000 + PAPER_SLIPPAGE_BPS if buy else 10000 - PAPER_SLIPPAGE_BPS
        limit_units = gross * bps // 10000 if buy else ceil_div(gross * bps, 10000)
        limit = Decimal(limit_units) / STABLE_SCALE
        volume = self._amount(quote)
        required = ((stable, limit),) if buy else (("METIS", volume),)
        return Leg(self.venue, self.base, stable, side, volume, volume,
                   Decimal(gross) / STABLE_SCALE, limit, ZERO, ZERO, None, None, required, "pool reserves",
                   quote.received, quote.expires, Evidence.INDICATIVE,
                   ("NetSwap Dry-Run result before network fees (gas excluded)",),
                   ("pool fee and price impact",), (), (), quote.block, False, ())

    def _dex_leg(self, quote, side):
        if self.public_observation:
            return self._pool_leg(quote, side)

        settings = self.dex.settings
        intent = self.dex.prepare(side.upper(), quote, self.wallet)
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
        reference = self._paper_fee_samples.get(side) if fees is None else None
        if reference is not None:
            estimate, samples = reference
            observed_cost = Decimal(quote.stable_fee(estimate)) / STABLE_SCALE
            evidence = Evidence.INDICATIVE
            notes = (f"Dry-Run swap fee uses {samples} historical Metis receipts; paper wallet starts ready",)
            unknown.append("complete METIS fee funding cannot be bounded")
        elif fees is None:
            evidence = Evidence.PARTIAL
            notes = ("NetSwap complete L1/L2 swap and prerequisite fee bounds unavailable",)
            unknown.append("complete METIS fee funding unknown")
        else:
            observed, maximum = fees
            observed_cost = Decimal(quote.stable_fee(observed)) / STABLE_SCALE
            bounded_cost = Decimal(quote.stable_fee(maximum)) / STABLE_SCALE
            evidence = Evidence.INDICATIVE
            notes = ("NetSwap L1/L2 estimated and bounded fees include required approval",)
        limit = Decimal(intent.limit) / STABLE_SCALE
        required = [("METIS", settings.reserve + Decimal(intent.value + maximum) / NATIVE_SCALE)]
        if buy:
            required.append(("m.USDT", limit))
        volume = self._amount(quote)
        return Leg(self.venue, self.base, "m.USDT", side, volume, volume,
                   Decimal(quote.buy if buy else quote.sell) / STABLE_SCALE,
                   limit, observed_cost, bounded_cost, None, None, tuple(required), "Router",
                   quote.received, quote.expires, evidence, notes, ("pool fee and price impact",),
                   tuple(unknown), tuple(blocks), quote.block, True,
                   (("METIS", Decimal(observed if fees is not None else estimate) / NATIVE_SCALE),)
                   if fees is not None or reference is not None else None)


class DualPairMetisWorker(IntegratedMetisWorker):
    """Run read-only Metis routes together with one KuCoin book and one paper ledger."""

    def __init__(self, dex, wallet, market, **kwargs):
        super().__init__(dex, wallet, market, public_observation=True, **kwargs)
        self.usdc_settings = Settings()

    def bind_execution(self, coordinator):
        raise ValueError("dual-pair Metis supports Simulation only")

    def control(self, command, changes):
        if command != "RELOAD" or not isinstance(changes, dict):
            raise ValueError("invalid Metis RELOAD")
        with self._lock:
            primary = dict(changes)
            secondary = reload_values(primary.pop("usdc", {}))
            if set(secondary) - {"amount", "profit_threshold", "enabled"}:
                raise ValueError("invalid m.USDC route settings")
            usdc = replace(self.usdc_settings, **secondary)
            status = super().control(command, primary)
            self.usdc_settings = usdc
            self._balance_due = float("-inf")
            return status

    def tick(self):
        with self._lock:
            return self._cycle()

    def _refresh_periodic(self):
        IntegratedSimulationWorker._refresh_periodic(self)

    def _read_dex_balance(self):
        try:
            balances = super()._read_dex_balance()
        except (RpcError, OSError, ValueError):
            balances = {}
            if self.logger:
                self.logger.warning("NetSwap METIS and m.USDT balances unavailable")
        try:
            with read_budget(2):
                balances["m.USDC"] = Decimal(self.dex.usdc_balance(self.wallet)) / STABLE_SCALE
        except (RpcError, OSError, ValueError):
            if self.logger:
                self.logger.warning("NetSwap m.USDC balance unavailable")
        return balances

    def _cycle(self):
        if self.mode != "Simulation":
            raise ValueError("dual-pair Metis supports Simulation only")
        primary = self.dex.settings
        routes = (
            ("m.USDT", primary, self.dex.pool_quote),
            ("m.USDC", self.usdc_settings, lambda: self.dex.usdc_pool_quote(
                replace(self.usdc_settings, quote_validity=primary.quote_validity)
            )),
        )
        enabled = [(stable, settings, read) for stable, settings, read in routes if settings.enabled]
        if not enabled:
            return SimulationCycle({}, ())
        if self.logger:
            self.logger.info("METIS Simulation cycle started for %s", ", ".join(route[0] for route in enabled))
        try:
            self._refresh_periodic()
            return self._compare_routes(enabled)
        finally:
            if self.logger:
                self.logger.info("METIS Simulation cycle ended")

    def _compare_routes(self, routes):
        quotes, quote_errors = {}, {}
        quote_validity = self.dex.settings.quote_validity
        route_budget = quote_validity / len(routes)
        for stable, _, read in routes:
            try:
                with read_budget(route_budget):
                    quotes[stable] = read()
            except (RpcError, OSError, ValueError) as error:
                quote_errors[stable] = self._quote_failure(error)

        book = metadata = None
        if quotes:
            try:
                with read_budget(quote_validity):
                    metadata = self.market.symbol(self.symbol)
                    book = self.market.snapshot(self.symbol)
            except (Unavailable, OSError, ValueError):
                if self.logger:
                    self.logger.warning("KuCoin %s full-depth snapshot unavailable", self.symbol)

        market_legs, assessments, paper_candidates = {}, [], []
        for stable, settings, _ in routes:
            quote = quotes.get(stable)
            venue = self.venue if stable == "m.USDT" else f"{self.venue} {stable}"
            worker = "METIS" if stable == "m.USDT" else "METIS/m.USDC"
            threshold = settings.profit_threshold
            reasons, dex_legs, cex_legs = [], {}, {}
            if quote is None:
                reasons.append(f"NetSwap {stable} quote unavailable ({quote_errors[stable]})")
            else:
                for side in ("buy", "sell"):
                    dex_legs[side] = self._pool_leg(quote, side, stable)
                    if book is None:
                        continue
                    key = (side, quote.amount)
                    if key not in market_legs:
                        try:
                            leg = self._market_leg(metadata, book, side, self._amount(quote))
                            market_legs[key] = replace(leg, expires=min(
                                leg.expires, leg.received + quote_validity
                            ))
                        except (Unavailable, ValueError, ArithmeticError):
                            market_legs[key] = None
                    cex_legs[side] = market_legs[key]
                if not all(cex_legs.get(side) for side in ("buy", "sell")):
                    reasons.append("KuCoin book, fee or full-volume bound unavailable")

            for label, buy, sell in (
                (f"{venue} buy / KuCoin sell", dex_legs.get("buy"), cex_legs.get("sell")),
                (f"KuCoin buy / {venue} sell", cex_legs.get("buy"), dex_legs.get("sell")),
            ):
                result = self._assess(worker, label, buy, sell, threshold, reasons)
                assessments.append((label, result))
                estimate = result.estimated_profit if result.estimated_profit is not None else result.profit
                if self.paper_ledger is not None and estimate is not None and estimate > threshold:
                    paper_candidates.append((estimate, worker, label, buy, sell, result, threshold))

        filled = set()
        for _, worker, label, buy, sell, result, threshold in sorted(
            paper_candidates, key=lambda item: item[0], reverse=True
        ):
            if worker in filled:
                continue
            status = self.paper_ledger.trade(worker, label, buy, sell, result, threshold, self.clock,
                                             allow_reset=not filled)
            if self.simulation_report is not None:
                self.simulation_report.append("paper_decisions.jsonl", worker=worker, direction=label, status=status)
            if self.logger:
                self.logger.info("%s Dry-Run %s", label, status)
            if status == "filled_dry_run":
                filled.add(worker)
        return SimulationCycle(quotes, tuple(assessments))
