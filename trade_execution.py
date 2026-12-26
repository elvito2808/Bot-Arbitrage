"""DEX-first execution over independently supplied, evidenced venue adapters."""

import notify_events as notify
import finance_publish as finance
from collections import defaultdict
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import replace
from decimal import Decimal, localcontext
import json
import sqlite3
from threading import Lock
from time import monotonic
from uuid import uuid4

from arbitrage import _fresh, _money
from balance_manager import BalanceManager, Requirement, Resource, startup_admitted
from execution_journal import execution_ownership
from execution_model import Actual, Policy, ZERO
from settlement import Observation, Position, reconcile


def _costs(requirements):
    costs = defaultdict(Decimal)
    for req in requirements:
        if not all(_money(v) for v in (req.principal, req.maximum_fee, req.protected)):
            raise ValueError("missing bounded funding")
        costs[req.resource] += req.principal + req.maximum_fee
    return costs


class ExecutionSession:
    """Shared by all execution workers while host ownership is held."""

    def __init__(self, journal, ownership, read_mode, *, clock=monotonic):
        self.journal, self.ownership, self.read_mode = journal, ownership, read_mode
        self.clock = clock
        self.admission = Lock()
        self.restarted = {row["id"] for row in journal.open()}
        self.balances = BalanceManager(journal.inspect, clock=clock)
        self.budgets = {}
        self.send_deadline = ContextVar("send_deadline", default=float("inf"))

    def authorized(self):
        try:
            return (self.read_mode() == "Normal" and self.ownership() is True
                    and startup_admitted(self.journal.inspect)
                    and self.journal.settlement_history_complete()
                    and self.clock() < self.send_deadline.get())
        except Exception:
            return False

    def can_admit(self):
        return self.authorized() and not self.restarted.intersection(row["id"] for row in self.journal.open()
                                                              if row["state"] == "ACTIVE")


@contextmanager
def owned_execution(journal, read_mode, *, clock=monotonic):
    """Keep ownership for the full lifetime of a shared execution session."""
    with execution_ownership() as ownership:
        yield ExecutionSession(journal, ownership, read_mode, clock=clock)


class TradeCoordinator:
    def __init__(self, session, worker, dex, market, read_available=None, *, trades=None, settlement=None):
        self.paired = worker in {"METIS", "METIS/m.USDC"}
        self.session, self.worker, self.dex, self.market = session, worker, dex, market
        self.read_available, self.trades = read_available or self._venue_balances, trades
        self.settlement = settlement
        self._lock = Lock()
        self.stop_requested = lambda: False
        self.reload_requested = lambda: False
        self.report_failure = None
        self.followup = None

    @property
    def pending(self):
        return self.session.journal.trade(self.worker) is not None

    def cycle(self, policy, *, draining=False, continue_trade=True, report=None, frame=None):
        with self._lock, localcontext() as precision:
            precision.prec = 100
            try:
                trade = self.session.journal.trade(self.worker)
                if trade and self.paired:
                    result = self._paired_result(trade, policy.timeout)
                    if result != "BLOCKED":
                        notify.emit("ok", key="Journal " + self.worker)
                    return result
                if trade:
                    return self._advance(trade, continue_trade, policy)
                if not draining and not self._admission_paused() and self.session.can_admit():
                    quote = None
                    if self.paired and hasattr(self.dex, "observe"):
                        try:
                            quote = notify.observed("Metis", self.dex.observe, frame)
                            notify.emit("ok", key="Quote " + self.worker)
                        except RuntimeError as error:
                            notify.emit("error", key="Quote " + self.worker)
                            if self.report_failure:
                                self.report_failure("route quote", error)
                            return None
                    for side in ("buy", "sell"):
                        try:
                            self.notice = None
                            try:
                                result = self._start(side, policy, report, quote)
                                notify.emit("ok", key=f"Preflight {self.worker} {side}")
                            finally:
                                if self.notice:
                                    finance.update(self.worker,side,"preflight_blocked")
                                    notify.opportunity(*self.notice, "preflight or admission blocked")
                        except (OSError, RuntimeError, ValueError, ArithmeticError, TypeError) as error:
                            notify.emit("error", key=f"Preflight {self.worker} {side}")
                            if self.report_failure:
                                self.report_failure(side, error)
                            continue
                        if result is not None:
                            return result
            except (OSError, sqlite3.Error, RuntimeError, ValueError, ArithmeticError, TypeError, KeyError) as error:
                notify.emit("error", key="Journal " + self.worker, critical=True)
                if self.report_failure:
                    self.report_failure("journal or reconciliation", error)
                return "BLOCKED"
        return None

    def _plans(self, side, policy):
        started = self.session.clock()
        first = self.dex.plan(side, policy.amount)
        second = self.market.plan("sell" if side == "buy" else "buy", policy.amount)
        if self.worker in {"METIS", "METIS/m.USDC"}:
            expiry = min(started + 10, first.expires, second.expires)
            first, second = replace(first, expires=expiry), replace(second, expires=expiry)
        self._valid_plan(first, policy.amount)
        self._valid_plan(second, policy.amount)
        return first, second

    def _valid_plan(self, plan, net):
        now = self.session.clock()
        if (not _money(net, positive=True) or plan.net != net or not isinstance(plan.cash_floor, Decimal)
                or not plan.cash_floor.is_finite() or not _fresh(now, plan.expires, now)
                or not plan.requirements or not plan.current()):
            raise ValueError("expired or unverified final plan")

    def _venue_balances(self, resources):
        values = {}
        for adapter in (self.dex, self.market):
            if any(key.venue == adapter.name.upper() for key in resources):
                values.update(adapter.available())
        return values

    def _observe(self, resources):
        values = dict(self.read_available(frozenset(resources)))
        if any(key not in values or not _money(values[key]) for key in resources):
            raise ValueError("authoritative available balances missing")
        return {key: values[key] for key in resources}

    def _position(self, resources):
        if self.paired:
            start = self.session.clock()
            values = self._observe(resources)
            return Observation({key: Position(value, ZERO, 0) for key, value in values.items()},
                               start, start + 10, "venue-available", True).validate(resources, self.session.clock())
        if self.settlement is None:
            raise ValueError("authoritative settlement provider unavailable")
        observation = self.settlement.observe(frozenset(resources))
        if not isinstance(observation, Observation):
            raise ValueError("authoritative account observation unavailable")
        return observation.validate(resources, self.session.clock())

    def _validate_position(self, trade, observation):
        before = Observation.read(json.loads(trade["baseline"]))
        if (before.source != observation.source or any(
                position.cursor < before.positions[key].cursor for key, position in observation.positions.items()
        )):
            raise ValueError("pre-dispatch observation precedes the trade baseline")

    @staticmethod
    def _resources(trade):
        return {Resource(**key) for key in json.loads(trade["resources"])}

    def _start(self, side, policy, report=None, quote=None):
        session, journal = self.session, self.session.journal
        if quote is not None:
            first = self.dex.preview(quote, side, policy.amount)
            second = self.market.plan("sell" if side == "buy" else "buy", policy.amount)
            self._valid_plan(second, policy.amount)
        else:
            first, second = self._plans(side, policy)
        estimate = first.cash_floor + second.cash_floor
        stable = "m.USDC" if self.worker == "METIS/m.USDC" else "m.USDT"
        if self.paired:finance.normal(self.worker,side,policy,first,second,estimate,session.clock)
        if estimate <= policy.threshold:
            notify.opportunity(stable, side, policy.amount, estimate, "below threshold")
            if report is not None:
                report.normal(self.worker, side, first, second, False)
            return None
        if report is not None:
            report.normal(self.worker, side, first, second, False)
            report.opportunity(stable, side, first.cash_floor + second.cash_floor, policy.threshold)
        self.notice = (stable, side, policy.amount, estimate)
        if quote is not None:
            try:
                first = self.dex.plan(side, policy.amount, quote=quote)
                self._valid_plan(first, policy.amount)
            except (OSError, RuntimeError, ValueError, ArithmeticError, TypeError) as error:
                if report is not None:
                    report.skipped(stable, side, "DEX preflight rejected (see diagnostic)")
                raise
        requirements = first.requirements + second.requirements
        if not self.paired and side == "sell":
            # Prefund quote headroom for a worse completion buy within the
            # frozen aggregate loss limit, including initial bounded fees.
            quote_funding = next((req for req in second.requirements if req.resource.asset == "USDT"), None)
            if quote_funding:
                headroom = first.cash_floor + second.cash_floor + policy.max_loss
                requirements += (Requirement(quote_funding.resource, headroom, ZERO, ZERO),)
        costs = _costs(requirements)
        ticket = session.balances.begin_refresh(costs)
        resources = frozenset(costs) | frozenset(first.affected) | frozenset(second.affected)
        baseline = self._position(resources)
        floors = defaultdict(Decimal)
        for item in requirements:
            floors[item.resource] = max(floors[item.resource], item.protected)
        values = {key: baseline.positions[key].available for key in costs}
        shortages = [(key, amount + floors[key], values[key]) for key, amount in costs.items()
                     if values[key] < amount + floors[key]]
        if shortages:
            finance.update(self.worker,side,"insufficient_funds","insufficient")
            notify.opportunity(*self.notice, "insufficient funds")
            self.notice = None
            if report is not None:
                for key, need, available in shortages:
                    report.skipped(stable, side, f"Insufficient balance: {key.venue} {key.asset} need {need}, available {available}")
            return None
        identity = uuid4().hex
        expiry = min(first.expires, second.expires, baseline.expires)
        with session.admission:
            if self._admission_paused() or not session.can_admit():
                return None
            if (costs.keys() & journal.uncertain_resources(identity)
                    or not session.balances.publish(ticket, values, expiry)
                    or not session.balances.reserve(identity, self.worker, requirements, expiry)):
                if report is not None:
                    report.skipped(stable, side, "Balance reservation unavailable (holds or expiry)")
                notify.emit("error", key="Reservation " + self.worker)
                if self.report_failure:
                    self.report_failure("balance reservation unavailable (funds, holds or expiry)", ValueError())
                return None
            try:
                notify.emit("ok", key="Reservation " + self.worker)
                journal.start(identity, self.worker, side, policy.record(), resources, baseline.record(), floors)
                if not session.balances.dispatch(identity, self.worker):
                    journal.finish(identity, "ABORTED")
                    notify.outcome({"id": identity, "worker": self.worker}, "ABORTED")
                    return None
            finally:
                session.balances.cancel(identity, self.worker)
            session.budgets[identity] = costs
        if self.paired:
            if report is not None:
                report.normal(self.worker, side, first, second, True)
            finance.update(self.worker,side,"admitted","sufficient")
            notify.opportunity(*self.notice, "eligible")
            self.notice = None
            return self._send_pair(identity, first, second, baseline, expiry)
        return self._send(journal.trade(self.worker), (), self.dex, self._joint(first, second), expiry)

    def _send_pair(self, identity, first, second, baseline, expiry):
        # Keep the original FOK limit, but send only after confirmed DEX success.
        session = self.session
        try:
            joint = self._joint(first, second)
            if not self._send_allowed(joint, expiry, initial=True):
                return "PAUSED"
            position = self._position(frozenset(baseline.positions))
            floors = defaultdict(Decimal)
            for item in joint.requirements:
                floors[item.resource] = max(floors[item.resource], item.protected)
            if any(position.positions[key].available < value + floors[key]
                   for key, value in _costs(joint.requirements).items()):
                return "BLOCKED"
            action = first.prepare()
            notify.emit("ok", key="Preparation " + self.worker)
            if not self._send_allowed(joint, expiry, initial=True):
                return "PAUSED"
            self.followup = (identity, second, action, False)
            return self._dispatch(identity, 0, self.dex, first, action, position.record(), expiry)
        except (OSError, RuntimeError, ValueError, ArithmeticError, TypeError) as error:
            notify.emit("error", key="Preparation " + self.worker)
            if self.report_failure:
                self.report_failure("preparation", error)
            return "BLOCKED"

    def _dispatch(self, trade, seq, adapter, plan, action, position, expiry):
        session = self.session
        if self._admission_paused() or not session.authorized() or session.clock() >= expiry:
            return "PAUSED"
        session.journal.intent(trade, seq, adapter.name, action.identity, plan.operation, action.proof, position)
        if seq == 0 and self.paired:
            # Internal correlation only. No notification on admission or submission.
            notify.emit("anchor", identity=trade, pair=self.worker)
        self._log(trade, "intent", action.identity, plan.operation, "pending", plan.net, (), None, seq)
        token = session.send_deadline.set(expiry)
        try:
            if not session.authorized() or self._admission_paused():
                return "UNKNOWN"
            action.send()
            notify.emit("ok", key="Submit " + adapter.name)
            return "PENDING"
        except Exception as error:
            notify.emit("error", key="Submit " + adapter.name, critical=True)
            if self.report_failure:
                self.report_failure(adapter.name, error)
            return "UNKNOWN"
        finally:
            session.send_deadline.reset(token)

    def _read_action(self, trade, action, timeout):
        if action["actual"] is not None:
            return Actual.read(json.loads(action["actual"]))
        adapter = self.dex if action["venue"] == self.dex.name else self.market
        try:
            actual = adapter.reconcile(action["identity"], json.loads(action["intent"]), timeout)
        except (OSError, RuntimeError, ValueError, TypeError, ArithmeticError, KeyError) as error:
            notify.emit("error", key="Reconcile " + adapter.name, critical=True)
            if self.report_failure:
                self.report_failure(adapter.name, error)
            return None
        if not isinstance(actual, Actual):
            notify.emit("error", key="Reconcile " + adapter.name, critical=True)
            return None
        notify.emit("ok", key="Reconcile " + adapter.name)
        self.session.journal.actual(trade, action["seq"], actual.record())
        self._log(trade, "result", action["identity"], action["operation"], actual.status,
                  actual.net, actual.fees, None, action["seq"])
        return actual

    def _paired_result(self, trade, timeout):
        session, identity = self.session, trade["id"]
        journal = session.journal
        if session.ownership() is not True:
            return "BLOCKED"
        actions = journal.actions(identity)
        if not actions:
            self.followup = None
            return self._finish(trade, "ABORTED", ZERO)
        swaps = [a for a in actions if a["venue"] == self.dex.name]
        orders = [a for a in actions if a["venue"] == self.market.name]
        if not 1 <= len(swaps) <= 2 or len(orders) > 1 or len(actions) != len(swaps) + len(orders):
            return "BLOCKED"
        observed = [self._read_action(identity, a, timeout) for a in swaps]
        # Only the live process retains the original FOK limit. Recovery is read-only.
        followup = self.followup
        if (followup and followup[0] == identity and not orders and not self._admission_paused()
                and session.authorized()):
            _, market_plan, original, retry_used = followup
            policy = json.loads(trade["policy"])
            attempts = int(dict(policy["settings"]).get("max_attempts", 2))
            position = json.loads(swaps[0]["observation"])
            if (not retry_used and len(swaps) == 1 and attempts == 2
                    and (not observed[0] or observed[0].status == "failed")):
                # Consume the retry opportunity even if preflight fails or the hash is unchanged.
                self.followup = (identity, market_plan, original, True)
                try:
                    options = {"previous": original.proof["nonce"]} if observed[0] is None else {}
                    retry = self.dex.plan(trade["side"], Decimal(policy["amount"]), **options)
                    if self._send_allowed(retry, retry.expires, initial=True):
                        action = retry.prepare()
                        if action.identity == original.identity:
                            if observed[0] is None:
                                token = session.send_deadline.set(retry.expires)
                                try:
                                    if self._send_allowed(retry, retry.expires, initial=True):
                                        original.send()
                                finally:
                                    session.send_deadline.reset(token)
                                observed[0] = self._read_action(identity, swaps[0], timeout)
                        else:
                            self._dispatch(identity, 1, self.dex, retry, action, position, retry.expires)
                            actions = journal.actions(identity)
                            if len(actions) == 2:
                                swaps.append(actions[-1])
                                observed.append(self._read_action(identity, swaps[-1], timeout))
                    notify.emit("ok", key="DEX retry")
                except (OSError, RuntimeError, ValueError, ArithmeticError, TypeError) as error:
                    notify.emit("error", key="DEX retry")
                    if self.report_failure:
                        self.report_failure("DEX retry", error)
            if any(a and a.status == "success" for a in observed):
                # Preserve the admitted FOK limit even after quote expiry: this is
                # completion of an executed DEX leg, not admission of a new trade.
                self._dispatch(identity, len(swaps), self.market, market_plan, market_plan.prepare(),
                               position, float("inf"))
                actions = journal.actions(identity)
                orders = actions[len(swaps):]
        if orders:
            self.followup = None
        results = {}
        if orders:
            results[self.market.name] = self._read_action(identity, orders[0], timeout)
        # Finality of one hash excludes the other only when they use the very same nonce.
        if len(swaps) == 2 and observed.count(None) == 1:
            proofs = [json.loads(a["intent"]) for a in swaps]
            if proofs[0]["nonce"] == proofs[1]["nonce"] and proofs[0]["wallet"] == proofs[1]["wallet"]:
                index = observed.index(None)
                displaced = swaps[index]
                actual = Actual("failed", ZERO, ZERO, ZERO, (), (), displaced["identity"])
                journal.actual(identity, displaced["seq"], actual.record())
                observed[index] = actual
                self._log(identity, "result", displaced["identity"], "same nonce", "superseded",
                          ZERO, (), None, displaced["seq"])
        if None in observed or None in results.values():
            return "UNKNOWN"
        successful = [a for a in observed if a.status == "success"]
        results[self.dex.name] = successful[0] if successful else observed[-1]
        statuses = {venue: results[venue].status if venue in results else "not_submitted"
                    for venue in (self.dex.name, self.market.name)}
        if len(successful) > 1:
            outcome = "INCOMPLETE"
        elif all(status == "success" for status in statuses.values()) and len({a.net for a in results.values()}) == 1:
            outcome = "COMPLETE"
        elif any(a.status != "failed" or a.net for a in results.values()):
            outcome = "INCOMPLETE"
        else:
            outcome = "FAILED"
        realized, valuation = None, None
        if outcome == "COMPLETE":
            dex, market = results[self.dex.name], results[self.market.name]
            # Adapter cash already includes pool impact and quote-currency fees.
            # A DEX may value native fees using the matched fill after both legs settle.
            buy = trade["side"] == "buy"
            matched = dex.cash < 0 < market.cash if buy else market.cash < 0 < dex.cash
            if matched and dex.net > 0 and dex.net == Decimal(json.loads(trade["policy"])["amount"]):
                value_pair = getattr(self.dex, "value_pair", None)
                if value_pair and dex.valuation is None:
                    realized, valuation = value_pair(dex, market)
                elif dex.realized is not None and market.realized is not None:
                    realized = dex.realized + market.realized
            if realized is not None and len(observed) == 2:
                failed = next(a for a in observed if a.status == "failed")
                if valuation and failed.fees and failed.fees[0][0] == "METIS":
                    gas = sum(value for _, value in failed.fees)
                    cost = gas * Decimal(valuation["vwap_usdt"])
                    realized -= cost
                    valuation.update(retry_gas_metis=str(gas), retry_gas_usdt=str(cost))
                elif failed.realized is not None:
                    realized += failed.realized
                else:
                    realized = valuation = None
        # Preserve legacy unresolved INCOMPLETE holds separately from final one-sided fills.
        state = "INCOMPLETE_FINAL" if outcome == "INCOMPLETE" else outcome
        with session.admission:
            journal.finish(identity, state, realized, {"venues": statuses, "outcome": outcome,
                           "operations": {a["venue"]: a["identity"] for a in actions},
                           "valuation": valuation,
                           "pnl_quality": "fill_vwap" if valuation else "exact" if realized is not None else "unknown",
                           "observed": {v: a.record() for v, a in results.items()}})
            session.balances.invalidate(self._resources(trade))
            session.balances.settle(identity, self.worker, "success" if outcome == "COMPLETE" else "failure",
                                    reconciled=True)
            session.budgets.pop(identity, None)
        self.followup = None
        notify.outcome(trade, outcome, actions, observed + ([results[self.market.name]] if orders else []), valuation)
        self._log(identity, "trade", "-", str(statuses), outcome, None, (), realized, None)
        return outcome

    def _advance(self, trade, continue_trade, runtime_policy):
        session, journal = self.session, self.session.journal
        identity = trade["id"]
        if trade["state"] == "INCOMPLETE":
            return "INCOMPLETE"
        actions = journal.actions(identity)
        record = json.loads(trade["policy"])
        policy = Policy(Decimal(record["amount"]), Decimal(record["threshold"]), Decimal(record["max_loss"]),
                        record["retries"], record["timeout"], tuple(tuple(item) for item in record["settings"]))
        if actions and actions[-1]["actual"] is None:
            action = actions[-1]
            adapter = self.market if action["venue"] == self.market.name else self.dex
            if adapter.name != action["venue"] or session.ownership() is not True:
                return "BLOCKED"
            started = session.clock()
            try:
                settlement = adapter.reconcile(action["identity"], json.loads(action["intent"]), policy.timeout)
            except (OSError, RuntimeError, ValueError, TypeError, ArithmeticError, KeyError):
                settlement = None
            if not isinstance(settlement, Actual) or session.clock() - started >= policy.timeout:
                self._log(identity, "result", action["identity"], action["operation"], "UNKNOWN",
                          None, (), None, action["seq"])
                return "UNKNOWN"
            journal.actual(identity, action["seq"], settlement.record())
            self._log(identity, "result", action["identity"], action["operation"], settlement.status,
                      settlement.net, settlement.fees, settlement.pnl, action["seq"], settlement.valuation)
            actions = journal.actions(identity)
        actuals = [Actual.read(json.loads(action["actual"])) for action in actions]
        if not actions:
            return self._finish(trade, "ABORTED", ZERO)
        pnl = sum((actual.pnl for actual in actuals), ZERO)
        dex_swap = [actual for action, actual in zip(actions, actuals) if action["operation"] == "swap"]
        market_actuals = [actual for action, actual in zip(actions, actuals) if action["venue"] == self.market.name]
        if not dex_swap and actuals[-1].status == "failed":
            return self._finish(trade, "FIRST_FAILED", pnl)
        if dex_swap and dex_swap[0].status == "failed" and not dex_swap[0].net:
            return self._finish(trade, "FIRST_FAILED", pnl)
        if dex_swap:
            residual = dex_swap[0].net - sum((actual.net for actual in market_actuals), ZERO)
            if residual == 0 and dex_swap[0].net > 0:
                return self._finish(trade, "COMPLETE", pnl)
            if residual <= 0 or len(market_actuals) >= 1 + policy.retries:
                return self._incomplete(trade, "residual or retry limit")
        # Recovery never submits, including after a crash between legs.
        if (identity in session.restarted or self.stop_requested()) and not dex_swap:
            return self._finish(trade, "FIRST_FAILED", pnl)
        if identity in session.restarted:
            return self._incomplete(trade, "restart requires authoritative operator disposition")
        if not session.authorized() or not continue_trade or runtime_policy.settings != policy.settings:
            return "PAUSED"
        side = trade["side"]
        if not dex_swap:
            first, second = self._plans(side, policy)
            if first.operation in {action["operation"] for action in actions}:
                return self._incomplete(trade, "prerequisite not reflected in fresh state")
            if pnl + first.cash_floor + second.cash_floor <= policy.threshold:
                return self._finish(trade, "FIRST_FAILED", pnl)
            self._check_remaining(trade, first.requirements + second.requirements, actuals)
            return self._send(trade, actions, self.dex, self._joint(first, second), min(first.expires, second.expires))
        second = self.market.plan("sell" if side == "buy" else "buy", residual)
        self._valid_plan(second, residual)
        if pnl + second.cash_floor < -policy.max_loss:
            self._log(identity, "completion", "-", "loss bound", "BLOCKED", residual, (), None, len(market_actuals))
            return "LOSS_BOUND"
        self._check_remaining(trade, second.requirements, actuals)
        return self._send(trade, actions, self.market, second, second.expires)

    @staticmethod
    def _joint(first, second):
        return replace(first, current=lambda: first.current() and second.current(),
                       requirements=first.requirements + second.requirements)

    def _check_remaining(self, trade, requirements, prior):
        costs = _costs(requirements)
        for actual in prior:
            for resource, debit in actual.debits:
                costs[resource] += debit
        budget = self.session.budgets[trade["id"]]
        if any(key not in budget or debit > budget[key] for key, debit in costs.items()):
            raise ValueError("remaining plan exceeds original reservation")
        required = _costs(requirements)
        floors = defaultdict(Decimal)
        for item in requirements:
            floors[item.resource] = max(floors[item.resource], item.protected)
        values = self._observe(required)
        if any(values[key] < debit + floors[key] for key, debit in required.items()):
            raise ValueError("refreshed funds are insufficient")

    def _send(self, trade, actions, adapter, plan, expiry):
        session, journal = self.session, self.session.journal
        identity = trade["id"]
        if not self._send_allowed(plan, expiry, initial=not actions):
            return "PAUSED"
        resources = self._resources(trade)
        position = self._position(resources)
        self._validate_position(trade, position)
        required = _costs(plan.requirements)
        floors = defaultdict(Decimal)
        for item in plan.requirements:
            floors[item.resource] = max(floors[item.resource], item.protected)
        if any(position.positions[key].available < amount + floors[key] for key, amount in required.items()):
            return "BLOCKED"
        action = plan.prepare()
        if not self._send_allowed(plan, expiry, initial=not actions):
            return "PAUSED"
        with session.admission:
            needed = {requirement.resource for requirement in plan.requirements}
            if needed & journal.uncertain_resources(identity):
                return "BLOCKED"
            position.validate(resources, session.clock())
            journal.intent(identity, len(actions), adapter.name, action.identity, plan.operation, action.proof,
                           position.record())
        # If the process dies or Normal ends here, only lookup
        # this durable identity. An absent order/receipt is not proof of failure.
        if not self._send_allowed(plan, min(expiry, position.expires), initial=not actions):
            return "UNKNOWN"
        self._log(identity, "intent", action.identity, plan.operation, "pending", plan.net, (), None,
                  sum(item["venue"] == adapter.name for item in actions))
        try:
            action.send()
        except Exception:
            return "UNKNOWN"
        return "PENDING"

    def _admission_paused(self):
        return self.stop_requested() or self.reload_requested()

    def _send_allowed(self, plan, expiry, *, initial):
        return ((not initial or not self._admission_paused())
                and self.session.clock() < expiry and plan.current()
                and self.session.authorized() and self.session.clock() < expiry
                and (not initial or not self._admission_paused()))

    def _finish(self, trade, state, pnl):
        session = self.session
        identity = trade["id"]
        journal = session.journal
        resources = self._resources(trade)
        realized = None
        evidence = None
        if state != "ABORTED":
            if self.settlement is None or not trade["baseline"]:
                return "BLOCKED"
            actions = journal.actions(identity)
            before = Observation.read(json.loads(trade["baseline"])).validate(resources)
            intervals = [((action["venue"], action["identity"]),
                          Observation.read(json.loads(action["observation"])),
                          Actual.read(json.loads(action["actual"]))) for action in actions]
            floors = {Resource(**key): Decimal(value) for key, value in json.loads(trade["floors"])}
            attribution = self.settlement.attribute(identity, before, tuple(key for key, _, _ in intervals))
            evidence = reconcile(before, intervals, attribution, floors, session.clock())
            actuals = [actual for _, _, actual in intervals]
            if all(actual.realized is not None for actual in actuals):
                realized = sum((actual.realized for actual in actuals), ZERO)
            evidence.update({"actual_cash": str(sum((actual.cash for actual in actuals), ZERO)),
                             "bounded_pnl": str(pnl),
                             "pnl_quality": "exact" if realized is not None else "bounded"})
        with session.admission:
            if evidence is not None:
                attribution.after.validate(resources, session.clock())
            session.balances.invalidate(resources)
            journal.finish(identity, state, realized, evidence)
            session.balances.settle(identity, self.worker, "success" if state == "COMPLETE" else "failure",
                                    reconciled=True)
            session.budgets.pop(identity, None)
        notify.outcome(trade, state)
        self._log(identity, "trade", "-", "-", state, None, (), realized, None)
        return state

    def _incomplete(self, trade, reason):
        self.session.journal.finish(trade["id"], "INCOMPLETE")
        self._log(trade["id"], "trade", "-", reason, "INCOMPLETE", None, (), None, None)
        return "INCOMPLETE"

    def _log(self, trade, event, venue_id, operation, state, net, fees, pnl, attempt, valuation=None):
        if self.trades:
            self.trades.info("trade_id=%s %s venue_id=%s operation=%s status=%s net=%s fees=%s %s=%s step=%s valuation=%s",
                             trade, event, venue_id, operation, state, net, fees,
                             "realized_pnl" if event == "trade" else "bounded_pnl", pnl, attempt,
                             valuation.record() if valuation else None)
