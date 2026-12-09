"""Read-only SaucerSwap/KuCoin integration for the first HBAR Worker."""

from dataclasses import dataclass, replace
from decimal import Decimal

from arbitrage import BalanceSnapshot, Evidence, Leg, Result, ZERO, evaluate
from dex.saucerswap.config import HBAR_SCALE, USDC_SCALE, atomic
from dex.saucerswap.execution import Fee
from dex.saucerswap.rpc import ABI as HEDERA_ABI, RpcError, TransportError, calldata as hedera_calldata
from paper_fee_samples import read_samples
from network_read import read_budget
from execution_model import Policy
from kucoin.client import FeePolicy, UnverifiedFeeTax, bounded_side
from kucoin.transport import Unavailable
from workers import HbarWorker, RELOADABLE

DEX = "SaucerSwap"
CEX = "KuCoin"
SYMBOL = "HBAR-USDT"


@dataclass(frozen=True)
class NativeCosts:
    """Injected full fee evidence for the exact unsigned request and quote block.

    The provider attests exact HBAR delivery and supplies any separate USDC
    costs. Unsupported HTS behavior must not be represented by this record.
    """

    block_hash: str
    side: str
    amount: int
    limit: int
    associated: bool
    operations: tuple[tuple[str, Fee], ...]
    hts_usdc: Decimal
    evidence: Evidence


@dataclass(frozen=True)
class SimulationCycle:
    dex_quote: object | None
    directions: tuple[tuple[str, Result], ...]


class IntegratedSimulationWorker(HbarWorker):
    def __init__(self, dex, wallet, market, *, private_balances=False,
                 fee_policies=None, verified_account_fees=False, observe_account_fees=False,
                 public_fee_estimates=False, logger=None):
        super().__init__(dex, wallet, clock=dex.clock, logger=logger)
        self.market = market
        self.private_balances = private_balances
        self.fee_policies = dict(fee_policies or {})
        self.verified_account_fees = verified_account_fees
        self.observe_account_fees = observe_account_fees
        self.public_fee_estimates = public_fee_estimates
        self._snapshots = {}
        self._balance_due = float("-inf")
        self._legacy_due = float("-inf")
        self._legacy_snapshot = None
        self._dex_balance = None
        self.execution = None
        self._execution_reload = None
        self._runtime_stop = None
        self.simulation_report = None
        self.paper_ledger = None
        self.paper_fee_hashes = {}
        self._paper_fee_samples = {}

    def bind_execution(self, coordinator):
        if coordinator.worker != self.base:
            raise ValueError("execution route does not match worker")
        self.execution = coordinator
        coordinator.stop_requested = self._stopping
        coordinator.reload_requested = self._reload_waiting

    def control(self, command, changes):
        with self._lock:
            if self.execution is not None and self.execution.pending and command == "RELOAD":
                if not isinstance(changes, dict) or set(changes) - RELOADABLE:
                    raise ValueError("invalid RELOAD or restart-only setting")
                self._candidate(changes)
                self._execution_reload = dict(changes)
                return "DEFERRED"
            return super().control(command, changes)

    def _execution_policy(self):
        settings = self.dex.settings
        return Policy(settings.amount, settings.profit_threshold, settings.max_loss,
                      settings.second_leg_retries, settings.receipt_timeout,
                      tuple((key, str(value)) for key, value in vars(settings).items()))

    def tick(self):
        with self._lock:
            if self.execution is not None and self.execution.pending:
                return self.execution.cycle(self._execution_policy(), draining=True)
            if self._execution_reload is not None:
                changes, self._execution_reload = self._execution_reload, None
                self.control("RELOAD", changes)
            if self.execution is not None and self.mode == "Normal" and self.dex.settings.enabled:
                return self.execution.cycle(self._execution_policy(), draining=self._stopping())
            return super().tick()

    def _stopping(self):
        return self._runtime_stop is not None and self._runtime_stop.is_set()

    def _reload_waiting(self):
        with self._reload_lock:
            return self._requested_reload is not None

    def run(self, stop):
        self._runtime_stop = stop
        try:
            super().run(stop)
        finally:
            if self.execution is not None:
                # One bounded drain turn. Any uncertain identity is preserved
                # for lookup on the next start.
                if self.execution.pending:
                    self.execution.cycle(self._execution_policy(), draining=True)

    def _candidate(self, changes):
        mode = changes.get("mode", self.mode)
        if mode == "Normal":
            if self.execution is None or not self.execution.session.authorized():
                raise ValueError("integrated Normal activation is unavailable")
            return replace(self.dex.settings, **{key: value for key, value in changes.items() if key != "mode"}), mode
        return super()._candidate(changes)

    def _refresh_periodic(self):
        start = self.clock()
        if start >= self._balance_due:
            self._balance_due = start + self.dex.settings.balance_interval
            self._dex_balance = None
            self._connected = False
            self._snapshots.pop(self.venue, None)
            try:
                values = self._read_dex_balance()
                self._snapshots[self.venue] = BalanceSnapshot(values, self.clock(), self._balance_due)
            except (RpcError, Unavailable, OSError, ValueError) as error:
                self._balance_due = start + min(self.dex.settings.interval, self.dex.settings.balance_interval)
                if self.logger:
                    detail = str(error) if isinstance(error, TransportError) else "read or validation failed"
                    self.logger.warning("%s available balance refresh failed (%s)", self.venue, detail)
        if self.private_balances:
            self._snapshots.pop(CEX, None)
            try:
                if hasattr(self.market, "available_snapshot"):
                    with read_budget(2):
                        frame = self.market.available_snapshot()
                else:
                    frame = self._legacy_balance_snapshot()
                if frame is not None:
                    self._snapshots[CEX] = frame
            except (RpcError, Unavailable, OSError, ValueError):
                if self.logger:
                    self.logger.warning("KuCoin available balance refresh failed")
        if self.logger:
            for venue in (self.venue, CEX):
                frame = self._snapshots.get(venue)
                if frame is None or not frame.received <= self.clock() < frame.expires:
                    self.logger.info("%s available balances unknown or expired", venue)
                else:
                    self.logger.info("%s available balances %s age=%.3fs",
                                     venue, frame.available, self.clock() - frame.received)

    def _legacy_balance_snapshot(self):
        # Compatibility with injected Stage 6 market providers.
        start = self.clock()
        if start >= self._legacy_due:
            self._legacy_due = start + self.dex.settings.balance_interval
            self._legacy_snapshot = None
            values = {asset: item.available for asset, item in self.market.balances(refresh=True).items()}
            self._legacy_snapshot = BalanceSnapshot(values, self.clock(), self._legacy_due)
        return self._legacy_snapshot

    def _amount(self, quote):
        return quote.amount

    def _connect_for_quote(self):
        if not self._connected:
            self.dex.connect()
            self._connected = True

    def _read_quote(self):
        return self.dex.quote()

    def _require_current(self, quote):
        self.dex.require_canonical(quote)

    def _market_leg(self, meta, book, side, amount):
        policy = self.fee_policies.get(side)
        known_policy = policy is not None and self.verified_account_fees
        selected_policy = policy or FeePolicy("quote")
        settings = self.market.settings
        account_rate = False
        unknown_tax = False
        if self.observe_account_fees and not known_policy:
            try:
                with read_budget(0.6):
                    settings = replace(settings, fee=self.market.taker_rate(self.symbol, side))
                account_rate = True
            except UnverifiedFeeTax:
                unknown_tax = True
            except Unavailable:
                if self.logger:
                    self.logger.warning("KuCoin %s %s account fee observation unavailable", self.symbol, side)
        quote, price, bound, fee_bound, kcs = bounded_side(
            book, meta, side, amount, selected_policy, settings, self.clock
        )
        required = [("USDT", bound + (fee_bound if selected_policy.currency == "quote" else ZERO))
                    if side == "buy" else (self.base, quote.net_size)]
        kind = Evidence.VERIFIED if known_policy else Evidence.INDICATIVE
        notes, unknown = [], []
        if not known_policy:
            source = "account taker-rate" if account_rate else "fixed-rate"
            notes.append(f"KuCoin {source} fee estimate; account deduction, rounding, tax or discount unverified")
            unknown.append("account fee debit policy unverified")
        if unknown_tax:
            kind = Evidence.PARTIAL
            notes.append("KuCoin reported a tax rate with unverified debit policy")
        if selected_policy.currency == "KCS":
            if side == "sell":
                kind = Evidence.PARTIAL
                fee_bound = ZERO
                notes.append("KuCoin KCS FOK sell fee has no enforceable upper bound")
                unknown.append("KCS sell fee funding cannot be bounded")
            else:
                required.append(("KCS", kcs))
        if self.logger:
            self.logger.debug("KuCoin %s depth=%s gross_base=%s net_base=%s worst=%s FOK_limit=%s "
                              "fee=%s %s source_timestamp=%s received=%s expires=%s",
                              side, quote.available, quote.gross_size, quote.net_size, quote.worst, price,
                              quote.fee, quote.fee_currency, book.exchange_ms, book.received, quote.expires)
        return Leg(CEX, self.base, "USDT", side, quote.net_size, quote.gross_size,
                   quote.gross, bound, quote.fee_usdt, fee_bound, quote.fee_currency, quote.fee,
                   tuple(required), book.source, book.received, quote.expires, kind,
                   tuple(notes), ("base-denominated fee reflected in gross size",)
                   if selected_policy.currency == "base" else (), tuple(unknown), (), book.exchange_ms, known_policy or not self.public_fee_estimates,
                   () if selected_policy.currency == "base" else ((quote.fee_currency, quote.fee),))

    def _refresh_paper_samples(self, **contract):
        for side, hashes in self.paper_fee_hashes.items():
            if side not in self._paper_fee_samples:
                reference = read_samples(self.dex, side, hashes, **contract)
                if reference is not None:
                    self._paper_fee_samples[side] = reference
                    if self.logger:
                        self.logger.info("Dry-Run %s fee reference validated from %d receipts", side, reference[1])

    def _quote_failure(self, error):
        return str(error) if isinstance(error, TransportError) else "read or validation failed"

    def _cycle(self):
        if self.mode != "Simulation":
            raise ValueError("integrated workers support Simulation only")
        if self.logger:
            self.logger.info("%s Simulation cycle started; wallet=%s threshold=%s USDT",
                             self.base, self.wallet, self.dex.settings.profit_threshold)
        quote, dex, market = None, {}, {}
        reasons = []
        try:
            self._refresh_periodic()
            try:
                self._connect_for_quote()
                quote = self._read_quote()
            except (RpcError, OSError, ValueError) as error:
                self._connected = False
                reasons.append(f"{self.venue} quote unavailable ({self._quote_failure(error)})")
            if quote is not None:
                try:
                    metadata = self.market.symbol(self.symbol)
                    book = self.market.snapshot(self.symbol)
                    if self.logger:
                        self.logger.info("KuCoin %s depth available via %s", self.symbol, book.source)
                except (Unavailable, OSError, ValueError):
                    reasons.append("KuCoin full-depth snapshot unavailable")
                else:
                    for side in ("buy", "sell"):
                        try:
                            market[side] = self._market_leg(metadata, book, side, self._amount(quote))
                        except (Unavailable, ValueError, ArithmeticError):
                            reasons.append(f"KuCoin {side} depth, fee valuation or FOK bounds unavailable")
                for side in ("buy", "sell"):
                    try:
                        dex[side] = self._dex_leg(quote, side)
                    except (RpcError, ValueError, ArithmeticError) as error:
                        reasons.append(f"{self.venue} {side} quote or bounds unavailable ({self._quote_failure(error)})")
                try:
                    self._require_current(quote)
                except (RpcError, OSError) as error:
                    dex.clear()
                    reasons.append(f"{self.venue} final quote validation failed ({self._quote_failure(error)})")
            assessments = []
            paper_candidates = []
            for label, buy, sell in (
                (f"{self.venue} buy / KuCoin sell", dex.get("buy"), market.get("sell")),
                (f"KuCoin buy / {self.venue} sell", market.get("buy"), dex.get("sell")),
            ):
                result = evaluate(buy, sell, self._snapshots, self.dex.settings.profit_threshold, clock=self.clock)
                if result.status == "unknown" and reasons:
                    result = Result("unknown", None, None, None, None, None, "unknown", tuple(reasons) + result.reasons)
                if self.logger:
                    for leg in (buy, sell):
                        if leg and self.clock() < leg.expires:
                            self.logger.info("%s %s %s net_volume=%s gross_total=%s %s gross_unit_price=%s source=%s",
                                             leg.venue, leg.side, leg.base, leg.target, leg.gross, leg.stable,
                                             leg.gross / leg.gross_base, leg.source)
                if result.expires is not None and self.clock() >= result.expires:
                    result = Result("unknown", None, None, None, None, None, "unknown",
                                    ("quote expired before reporting",))
                if self.logger:
                    self.logger.info("%s status=%s evidence=%s profit=%s estimated_profit=%s bounded_profit=%s partial_subtotal=%s "
                                     "bounded_subtotal=%s threshold=%s estimate_above_threshold=%s "
                                     "independent_funding=%s reasons=%s",
                                     label, result.status, result.evidence, result.profit, result.estimated_profit, result.bounded_profit,
                                     result.subtotal if result.status == "partial" else None,
                                     result.bounded_subtotal if result.status == "partial" else None,
                                     self.dex.settings.profit_threshold, result.estimated_above_threshold,
                                     result.funding, "; ".join(result.reasons))
                if self.simulation_report is not None:
                    self.simulation_report.assessment(self.base, label, buy, sell, result, self.dex.settings.profit_threshold)
                assessments.append((label, result))
                estimate = result.estimated_profit if result.estimated_profit is not None else result.profit
                if self.paper_ledger is not None and estimate is not None and estimate > self.dex.settings.profit_threshold:
                    paper_candidates.append((estimate, label, buy, sell, result))
            for _, label, buy, sell, result in sorted(paper_candidates, key=lambda item: item[0], reverse=True):
                status = self.paper_ledger.trade(self.base, label, buy, sell, result,
                                                 self.dex.settings.profit_threshold, self.clock)
                self.simulation_report.append("paper_decisions.jsonl", worker=self.base, direction=label, status=status)
                if status == "filled_dry_run":
                    break
            return SimulationCycle(quote, tuple(assessments))
        finally:
            if self.logger:
                self.logger.info("%s Simulation cycle ended; no trade", self.base)


class IntegratedHbarWorker(IntegratedSimulationWorker):
    base, venue, symbol = "HBAR", DEX, SYMBOL

    def __init__(self, dex, wallet, market, *, native_costs=None, relay_fee_diagnostic=False, **kwargs):
        super().__init__(dex, wallet, market, **kwargs)
        self.native_costs = native_costs
        self.relay_fee_diagnostic = relay_fee_diagnostic
        self._hts = None

    def _read_dex_balance(self):
        self._hts = None
        self.dex.connect()
        self._connected = True
        with read_budget(3):
            balance = self.dex.balances(self.wallet)
        self._dex_balance = balance
        if self.public_fee_estimates:
            self._hts = self.dex.observe_hts(self.wallet)
        if self.paper_fee_hashes:
            methods = {"buy": "swapTokensForExactETH", "sell": "swapExactETHForTokens"}
            self._refresh_paper_samples(
                router=self.dex.router, methods=methods, abi=HEDERA_ABI,
                selector=lambda side: bytes.fromhex(hedera_calldata(methods[side], *(
                    (0, 0, [], self.wallet, 0) if side == "buy" else (0, [], self.wallet, 0)))[2:10]),
                route={"buy": (self.dex.usdc, self.dex.whbar), "sell": (self.dex.whbar, self.dex.usdc)},
                path_index={"buy": 2, "sell": 1},
            )
        return {"HBAR": Decimal(balance.hbar_units) / HBAR_SCALE,
                "USDC": Decimal(balance.usdc_units) / USDC_SCALE}

    def _full_native(self, quote, swap, need_approval, balance_known):
        if self.native_costs is None or not balance_known:
            return None
        item = self.native_costs(quote, swap)
        if (not isinstance(item, NativeCosts) or item.block_hash != quote.block_hash or item.side != swap.side
                or item.amount != quote.hbar_units or item.limit != swap.usdc_limit
                or not isinstance(item.evidence, Evidence) or item.evidence not in (Evidence.VERIFIED, Evidence.INDICATIVE)
                or type(item.associated) is not bool or not isinstance(item.hts_usdc, Decimal)
                or not item.hts_usdc.is_finite() or item.hts_usdc < 0):
            return None
        fees = dict(item.operations)
        expected = {"swap"}
        if not item.associated:
            expected.add("associate_usdc")
        if need_approval:
            expected.add("approve_usdc")
        cap = atomic(self.dex.settings.fee_cap, HBAR_SCALE)
        if set(fees) != expected or len(fees) != len(item.operations) or any(
            not isinstance(fee, Fee) or type(fee.estimated_tinybars) is not int
            or type(fee.enforced_maximum_tinybars) is not int
            or not 0 < fee.estimated_tinybars <= fee.enforced_maximum_tinybars <= cap
            for fee in fees.values()
        ):
            return None
        return item, sum(x.estimated_tinybars for x in fees.values()), sum(
            x.enforced_maximum_tinybars for x in fees.values()
        )

    def _dex_leg(self, quote, side):
        swap = self.dex.prepare(side.upper(), quote, self.wallet)
        buy = side == "buy"
        bound = Decimal(swap.usdc_limit) / USDC_SCALE
        observed = quote.buy_total if buy else quote.sell_total
        snapshot = self._snapshots.get(DEX)
        balance = self._dex_balance if snapshot and self.clock() < snapshot.expires else None
        allowance_cap = atomic(self.dex.settings.allowance_cap, USDC_SCALE)
        blocks, funding_unknown = [], []
        if buy and (swap.usdc_limit > allowance_cap or (balance and balance.usdc_allowance > allowance_cap)):
            blocks.append("bounded USDC allowance policy exceeded")
        need_approval = buy and balance is not None and balance.usdc_allowance < swap.usdc_limit
        if buy and balance is None:
            funding_unknown.append("USDC allowance unavailable")
        try:
            full = self._full_native(quote, swap, need_approval, not buy or balance is not None)
        except (RpcError, Unavailable, OSError, ValueError, TypeError):
            full = None
        hts = ZERO
        if full:
            evidence, estimated, maximum = full
            hts = evidence.hts_usdc
            kind = evidence.evidence
            notes = ("SaucerSwap fee operations: " + ", ".join(name for name, _ in evidence.operations),)
        else:
            estimated = None
            if self.relay_fee_diagnostic:
                try:
                    with read_budget(min(0.8, max(0, quote.expires - self.clock() - 0.5))):
                        estimated = self.dex.estimate_relay_fee(
                            swap, quote, enforce_policy=not self.public_fee_estimates
                        )
                except (RpcError, OSError):
                    pass
            maximum = None
            kind = Evidence.PARTIAL
            notes = ("SaucerSwap complete native and prerequisite costs unknown"
                     + ("; relay gas estimate shown separately" if estimated is not None else ""),)
            hts_observation = self._hts if balance is not None else None
            if hts_observation is not None:
                for symbol, schedule in (("USDC", hts_observation.usdc_fees), ("WHBAR", hts_observation.whbar_fees)):
                    if schedule is None:
                        notes += (f"{symbol} HTS custom fee schedule unknown",)
                    elif any(schedule):
                        notes += (f"{symbol} HTS custom fees present; swap cost not valued",)
                    else:
                        notes += (f"{symbol} HTS custom fee schedule empty",)
            else:
                notes += ("SaucerSwap HTS custom fee schedules unknown",)
            funding_unknown.append("complete native fee funding unknown")
            if not buy:
                associated = hts_observation.usdc_associated if hts_observation is not None else None
                if associated is False:
                    funding_unknown.append("USDC association or automatic association eligibility required")
                elif associated is None:
                    funding_unknown.append("USDC association unknown")
            if need_approval:
                funding_unknown.append("bounded approval required; cost unknown")
            if self.public_fee_estimates and estimated is not None:
                if (self.paper_ledger is not None and hts_observation is not None
                        and hts_observation.usdc_fees == ((), (), ())
                        and hts_observation.whbar_fees == ((), (), ())
                        and (buy and balance is not None and not need_approval
                             or not buy and hts_observation.usdc_associated is True)):
                    kind = Evidence.INDICATIVE
                    notes += ("Dry-Run swap gas estimated by Hedera RPC; no additional token fee observed",)
                if estimated > atomic(self.dex.settings.fee_cap, HBAR_SCALE):
                    blocks.append("relay gas estimate exceeds the native fee cap")
                notes += ("Partial subtotal includes the available relay gas estimate",)
            reference = self._paper_fee_samples.get(side)
            if (kind == Evidence.PARTIAL and reference is not None and hts_observation is not None
                    and hts_observation.usdc_fees == ((), (), ()) and hts_observation.whbar_fees == ((), (), ())):
                estimated, samples = reference
                kind = Evidence.INDICATIVE
                notes = (f"Dry-Run swap gas uses {samples} historical EVM receipts; paper wallet starts ready",)
        known = (quote.liquidity.usdc_fee(estimated) + hts if full
                 else quote.liquidity.usdc_fee(estimated) if self.public_fee_estimates and estimated else ZERO)
        bounded = quote.liquidity.usdc_fee(maximum) + hts if full else ZERO
        required = [("HBAR", self.dex.settings.reserve + (ZERO if buy else quote.amount)
                     + (Decimal(maximum) / HBAR_SCALE if full else ZERO))]
        if buy:
            required.append(("USDC", bound + hts))
        leg = Leg(DEX, "HBAR", "USDC", side, quote.amount, quote.amount, observed, bound,
                  known, bounded, None, None, tuple(required), "Router", quote.received, quote.expires,
                  kind, notes, ("pool fee and price impact",), tuple(funding_unknown), tuple(blocks),
                  quote.block, bool(full) or not self.public_fee_estimates,
                  (("HBAR", Decimal(estimated) / HBAR_SCALE), ("USDC", hts)) if kind != Evidence.PARTIAL else None)
        if self.logger:
            self.logger.debug("SaucerSwap %s block=%s reserve_hbar=%s reserve_usdc=%s bound=%s "
                              "known_cost=%s bounded_cost=%s relay_or_native_tinybars=%s expiry=%s",
                              side, quote.block, quote.liquidity.hbar, quote.liquidity.usdc, bound,
                              known, bounded, estimated, quote.expires)
        return leg
