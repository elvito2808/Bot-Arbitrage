"""One host-fenced financial coordinator, independent Worker price cycles."""
from collections import defaultdict
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from decimal import Decimal, localcontext
import json
from threading import Lock
from time import monotonic
from uuid import uuid4

from arbitrage import _fresh, _money
from balance_manager import BalanceManager, Requirement, Resource, startup_admitted
from execution_journal import execution_ownership
from execution_model import Actual, Plan, Policy, PreparedAction, ZERO
from settlement import Observation, Position
from shared_journal import ROUTES
from owner_pricing import QUICKSWAP_NETWORK_USDT


def costs(requirements):
    result, floors = defaultdict(Decimal), defaultdict(Decimal)
    for r in requirements:
        if not isinstance(r, Requirement) or not all(_money(v) for v in (r.principal, r.maximum_fee, r.protected)):
            raise ValueError("unverified reservation requirement")
        result[r.resource] += r.principal + r.maximum_fee
        floors[r.resource] = max(floors[r.resource], r.protected)
    return dict(result), dict(floors)


@dataclass(frozen=True)
class Route:
    name: str
    dex: object
    market: object
    policy: Policy
    attempts: int = 2
    retry: int = 5
    interval: int = 5
    enabled: bool = True
    active: object = lambda: True
    balance_interval: int = 1800
    liquidity_interval: int = 300
    admit: object = lambda: True

    def __post_init__(self):
        if (self.name not in ROUTES or (self.dex.name, self.market.symbol) != ROUTES[self.name]
                or self.market.name != "KuCoin" or not isinstance(self.policy, Policy)
                or type(self.attempts) is not int or self.attempts not in (1, 2)
                or any(type(n) is not int or n <= 0 for n in (self.retry, self.interval,self.balance_interval,self.liquidity_interval))
                or type(self.enabled) is not bool or not callable(self.active) or not callable(self.admit)):
            raise ValueError("invalid shared execution route")


@dataclass
class _Live:
    route: Route
    first: Plan
    second: Plan
    completion: PreparedAction
    budget: dict
    floors: dict
    retry_at: float | None = None


@contextmanager
def shared_ownership(journal_factory, read_mode, *, clock=monotonic):
    """Only the shared coordinator takes the existing host fence, before DB setup."""
    with execution_ownership() as ownership:
        journal = journal_factory(ownership)
        yield SharedCoordinator(journal, ownership, read_mode, clock=clock)


class SharedCoordinator:
    def __init__(self, journal, ownership, read_mode, *, clock=monotonic):
        if ownership() is not True:
            raise RuntimeError("shared coordinator requires host ownership")
        self.journal, self.ownership, self.read_mode, self.clock = journal, ownership, read_mode, clock
        self.balances = BalanceManager(journal.inspect, clock=clock, families=journal.families)
        self._gate = Lock()
        self.admit_new = lambda: True
        self._phase = ContextVar("shared_action_phase", default=None)
        self._live = {}
        self._routes = {}
        self.last_available = {}
        self.observed_at = {}
        self.on_finish=lambda *args:None
        self._account_due = 0
        self._dex_due = {}
        self._liquidity_due = {}
        self.liquidity = {}

    def add(self, route):
        if (route.name in self._routes or route.market.account != self.journal.account):
            raise ValueError("both Workers must use the same verified KuCoin account")
        self._routes[route.name] = route

    def _armed(self, route):
        try:
            return (self._routes.get(route.name) is route and route.enabled and route.active() is True
                    and self.ownership() is True and self.read_mode() == "Normal"
                    and startup_admitted(self.journal.inspect, families=self.journal.families)
                    and self.journal.settlement_history_complete())
        except Exception:
            return False

    def may_sign(self, name):
        scope = self._phase.get()
        return bool(scope and scope[0] == name and scope[2] == "sign" and self.clock() < scope[3]
                    and self._armed(self._routes[name]) and self.journal.trade(name)["id"] == scope[1]
                    and self._guard(scope[5]))

    def may_send(self, name):
        scope = self._phase.get()
        if not scope or scope[0] != name or scope[2] != "send" or self.clock() >= scope[3]:
            return False
        try:
            return (self._armed(self._routes[name]) and self.journal.trade(name)["id"] == scope[1]
                    and any(a["identity"] == scope[4] and a["actual"] is None
                            for a in self.journal.actions(scope[1])) and self._guard(scope[5]) and self.clock() < scope[3])
        except Exception:
            return False

    @staticmethod
    def _guard(check):
        try:
            return check() is True
        except Exception:
            return False

    def pending(self, route):
        return self.journal.trade(route.name) is not None

    def _valid(self, plan, route, operation):
        return (isinstance(plan, Plan) and plan.operation == operation and plan.net == route.policy.amount
                and isinstance(plan.cash_floor, Decimal) and plan.cash_floor.is_finite()
                and plan.requirements and self.clock() < plan.expires and plan.current() is True
                and self.clock() < plan.expires)

    def _position(self, route, resources, expiry=float("inf")):
        """One shared-account observation per admission/dispatch; no Worker owns CEX balances."""
        start = self.clock()
        rows = route.dex.available() | route.market.available()
        if any(r not in rows or not _money(rows[r]) or (r.venue == "KUCOIN" and r.account != self.journal.account)
               for r in resources):
            raise ValueError("authoritative shared balances incomplete")
        self._forget_balances(route,account=True)
        self.last_available.update(rows)
        self.observed_at.update({resource:start for resource in rows})
        return Observation({r: Position(rows[r], ZERO, 0) for r in resources}, start,
                           min(start+10, expiry), "shared-venue-available", True).validate(resources, self.clock())

    def _forget_balances(self,route,*,account=False,dex=True):
        # NetSwap's two stable pools share native METIS, but each observes a
        # different stable balance. Never discard or freshen the other pool.
        dex_resources={route.dex.base,route.dex.stable}
        if getattr(route.dex,"native",None) is not None:dex_resources.add(route.dex.native)
        for resource in tuple(self.last_available):
            if (account and resource.venue=="KUCOIN") or (dex and resource in dex_resources):
                self.last_available.pop(resource,None)
                self.observed_at.pop(resource,None)

    def refresh_observation(self,route):
        """Periodic shared account refresh, separate from opportunity scans."""
        if not self._gate.acquire(blocking=False):
            return False
        try:
            if self.ownership() is not True:
                return False
            now = self.clock()
            if now >= self._account_due:
                self._forget_balances(route,account=True,dex=False)
                try:
                    values = route.market.available()
                    if any(r.venue!="KUCOIN" or r.account!=self.journal.account or not _money(v)
                           for r,v in values.items()):
                        raise ValueError("invalid shared balance observation")
                    self.last_available = self.last_available | values
                    self.observed_at.update({r:now for r in values})
                    self._account_due = self.clock()+min(r.balance_interval for r in self._routes.values())
                except Exception:
                    self._account_due = self.clock()+route.retry
            if now >= self._dex_due.get(route.name,0):
                self._forget_balances(route)
                try:
                    values=route.dex.available()
                    if any(r.venue!=route.dex.name.upper() or not _money(v) for r,v in values.items()):
                        raise ValueError("invalid DEX balance observation")
                    self.last_available.update(values)
                    self.observed_at.update({r:now for r in values})
                    self._dex_due[route.name] = self.clock()+route.balance_interval
                except Exception:
                    self._dex_due[route.name] = self.clock()+route.retry
            return True
        finally:
            self._gate.release()

    def observe_liquidity(self,route,quote):
        # Both routes inspect reserves while fetching every DEX quote; maintain
        # a separately scheduled diagnostic view without a second network read.
        if self.clock() >= self._liquidity_due.get(route.name,0):
            self.liquidity[route.name] = (self.clock(), quote is not None)
            self._liquidity_due[route.name] = self.clock()+route.liquidity_interval

    @staticmethod
    def _funded(position, budget, floors):
        return all(position.positions[r].available >= v + floors.get(r, ZERO) for r,v in budget.items())

    def start(self, route, side, first, second):
        """Price observations precede this method; busy financial execution never queues."""
        if not self._gate.acquire(blocking=False):
            return "BUSY"
        try:
            with localcontext() as ctx:
                ctx.prec = 100
                if self.admit_new() is not True or not self._guard(route.admit) or not self._armed(route):
                    return "DISARMED"
                if self.journal.open():
                    return "BUSY"
                if not self._valid(first, route, "swap") or not self._valid(second, route, "fok"):
                    return "STALE"
                if first.cash_floor + second.cash_floor <= route.policy.threshold:
                    return "BELOW_THRESHOLD"
                requirements = first.requirements + second.requirements
                if route.attempts == 2:
                    # Only a verified revert permits a retry: principal is held
                    # once, but both DEX maximum fee debits must be prefunded.
                    requirements += tuple(Requirement(r.resource, ZERO, r.maximum_fee, r.protected)
                                          for r in first.requirements if r.maximum_fee)
                budget, floors = costs(requirements)
                resources = frozenset(budget) | frozenset(first.affected) | frozenset(second.affected)
                if any(r.venue == "KUCOIN" and r.account != self.journal.account for r in resources):
                    return "BLOCKED"
                expiry = min(first.expires, second.expires)
                ticket = self.balances.begin_refresh(budget)
                position = self._position(route, resources, expiry)
                identity = uuid4().hex
                if (not self._funded(position, budget, floors)
                        or not self.balances.publish(ticket, {r: position.positions[r].available for r in budget},
                                                     position.expires)
                        or not self.balances.reserve(identity, route.name, requirements, position.expires)):
                    return "INSUFFICIENT"
                try:
                    completion = second.prepare()  # freeze clientOid + limit; no order submission
                    if not isinstance(completion, PreparedAction) or not self._guard(route.admit) or not self._armed(route):
                        return "BLOCKED"
                    if not self._valid(first, route, "swap") or not self._valid(second, route, "fok"):
                        return "STALE"
                    self.journal.start_shared(identity, route.name, side, route.policy, resources,
                        position.record(), floors, requirements, {"identity": completion.identity, "proof": completion.proof},
                        route.attempts, route.retry)
                    if not self.balances.dispatch(identity, route.name):
                        self.journal.finish(identity, "ABORTED")
                        return "STALE"
                    self._live[identity] = _Live(route, first, second, completion, budget, floors)
                finally:
                    self.balances.cancel(identity, route.name)
                return self._send_dex(route, identity, first, position, min(expiry,position.expires), 0, second)
        except Exception:
            # A committed intent stays open regardless of what the transport returned.
            return "BLOCKED"
        finally:
            self._gate.release()

    def _send_dex(self, route, identity, plan, position, expiry, seq, market_plan):
        live = self._live[identity]
        def eligible():
            # Only local market/fee evidence at the irreversible boundary.
            # A DEX retry may use a new quote, but never a widened hedge.
            return (self._valid(market_plan, route, "fok")
                    and route.market.completion_current(live.completion.proof) is True)
        if not self._armed(route) or self.clock() >= expiry or not plan.current() or not self._guard(eligible):
            return "PAUSED"
        token = self._phase.set((route.name, identity, "sign", expiry, None, eligible))
        try:
            action = plan.prepare()
        finally:
            self._phase.reset(token)
        if not isinstance(action, PreparedAction):
            return "BLOCKED"
        if not self._armed(route) or self.clock() >= expiry or not plan.current() or not self._guard(eligible):
            return "PAUSED"
        return self._send(route, identity, seq, route.dex.name, "swap", action, position, expiry, eligible)

    def _send(self, route, identity, seq, venue, operation, action, position, expiry, eligible):
        if not self._armed(route) or not self._guard(eligible) or self.clock() >= expiry:
            return "PAUSED"
        self.journal.intent(identity, seq, venue, action.identity, operation, action.proof, position.record())
        token = self._phase.set((route.name, identity, "send", expiry, action.identity, eligible))
        try:
            if not self.may_send(route.name):
                return "UNKNOWN"
            action.send()
            return "PENDING"
        except Exception:
            return "UNKNOWN"
        finally:
            self._phase.reset(token)

    def _read_actual(self, route, trade, action):
        if action["actual"] is not None:
            return Actual.read(json.loads(action["actual"]))
        adapter = route.dex if action["venue"] == route.dex.name else route.market
        if adapter.name != action["venue"]:
            return None
        try:
            actual = adapter.reconcile(action["identity"], json.loads(action["intent"]), route.policy.timeout)
            if (not isinstance(actual, Actual) or any(r not in self._resources(trade) for r,_ in actual.deltas)
                    or any(r.venue != adapter.name.upper() for r,_ in actual.deltas)
                    or (actual.status == "failed" and (actual.net or actual.cash))
                    or (actual.status == "success" and actual.net != Decimal(json.loads(trade["policy"])["amount"]))):
                return None
            self.journal.actual(trade["id"], action["seq"], actual.record())
            # A later admission must never reuse a stale pre-trade available balance.
            self.balances.invalidate(self._resources(trade))
            self.last_available = {}
            self.observed_at.clear()
            self._account_due = 0
            self._dex_due[route.name] = 0
            return actual
        except Exception:
            return None

    @staticmethod
    def _resources(trade):
        return frozenset(Resource(**key) for key in json.loads(trade["resources"]))

    def _remaining(self, trade, route, live, requirements, actuals):
        required, floors = costs(requirements)
        spent = defaultdict(Decimal)
        for actual in actuals:
            for r, amount in actual.debits:
                spent[r] += amount
        if any(spent[r]+required.get(r,ZERO) > live.budget.get(r,ZERO) for r in spent.keys() | required.keys()):
            return None
        position = self._position(route, self._resources(trade))
        if not self._funded(position, required, floors):
            return None
        return position

    def advance(self, route):
        # Contention on another execution/reconciliation is a skip, not a blocking wait.
        if not self._gate.acquire(blocking=False):
            return "BUSY"
        try:
            with localcontext() as ctx:
                ctx.prec = 100
                if self.ownership() is not True:
                    return "BLOCKED"
                trade = self.journal.trade(route.name)
                if not trade:
                    return None
                if trade["state"] == "INCOMPLETE":
                    return "INCOMPLETE"
                actions = self.journal.actions(trade["id"])
                if not actions:
                    return self._finish(route, trade, "ABORTED", [], actions)
                actuals = [self._read_actual(route, trade, a) for a in actions]
                if any(a is None for a in actuals):
                    return "UNKNOWN"
                # Never assume a different trade or a partially filled venue is the hedge.
                swaps = [a for a,r in zip(actuals,actions) if r["venue"] == route.dex.name]
                orders = [a for a,r in zip(actuals,actions) if r["venue"] == route.market.name]
                if (not swaps or len(swaps)>2 or len(orders)>1
                        or len(swaps)+len(orders)!=len(actions)):
                    return self._finish(route, trade, "INCOMPLETE", actuals, actions)
                amount = Decimal(json.loads(trade["policy"])["amount"])
                successes = [a for a in swaps if a.status == "success" and a.net == amount]
                if orders:
                    complete = len(successes)==1 and orders[0].status=="success" and orders[0].net==amount
                    return self._finish(route, trade, "COMPLETE" if complete else "INCOMPLETE", actuals, actions)
                live = self._live.get(trade["id"])
                if successes:
                    if (len(successes)!=1 or len([a for a in swaps if a.status!="failed"])!=1
                            or not live or not self._armed(route)):
                        return self._finish(route, trade, "INCOMPLETE", actuals, actions)
                    # Original FOK, not a newly priced/widened order. Quote expiry
                    # limits new opportunities, not completion of a proved first leg.
                    checker = getattr(route.market, "completion_current", None)
                    def eligible():
                        return checker is not None and checker(live.completion.proof) is True
                    if not self._guard(eligible):
                        return self._finish(route, trade, "INCOMPLETE", actuals, actions)
                    position = self._remaining(trade,route,live,live.second.requirements,actuals)
                    if position is None or not self._guard(eligible):
                        return self._finish(route, trade, "INCOMPLETE", actuals, actions)
                    expiry = live.completion.proof.get("fee_expiry")
                    expiry = min(position.expires, expiry) if expiry is not None else position.expires
                    outcome = self._send(route,trade["id"],len(actions),route.market.name,"fok",
                                         live.completion,position,expiry,eligible)
                    if outcome == "PAUSED":
                        return self._finish(route, trade, "INCOMPLETE", actuals, actions)
                    return outcome
                if any(a.status!="failed" or a.net for a in swaps):
                    return self._finish(route,trade,"INCOMPLETE",actuals,actions)
                # No exposure: at most one re-admission of the original direction.
                if not live or route.attempts==1 or len(swaps)==2 or not self._armed(route):
                    return self._finish(route,trade,"FAILED",actuals,actions)
                if live.retry_at is None:
                    live.retry_at = self.clock()+route.retry
                    return "RETRY_WAIT"
                if self.clock() < live.retry_at:
                    return "RETRY_WAIT"
                try:
                    retry = route.dex.plan(trade["side"],amount)
                    fresh = route.market.plan("sell" if trade["side"]=="buy" else "buy",amount)
                    # Fresh book must support the original order's exact size and
                    # price boundary (never a new submitted clientOid or a wider price).
                    # Preparing a candidate FOK is local only, does not submit.
                    candidate=fresh.prepare().proof["payload"]
                    frozen=live.completion.proof["payload"]
                    if (candidate["symbol"]!=frozen["symbol"] or candidate["side"]!=frozen["side"]
                            or Decimal(candidate["size"])!=Decimal(frozen["size"])
                            or (Decimal(candidate["price"])>Decimal(frozen["price"]) if frozen["side"]=="buy"
                                else Decimal(candidate["price"])<Decimal(frozen["price"]))):
                        raise ValueError("retry no longer supports frozen FOK price and size")
                    # Fresh book must support at least the frozen order economics.
                    if (not self._valid(retry,route,"swap") or not self._valid(fresh,route,"fok")
                            or fresh.cash_floor < live.second.cash_floor
                            or getattr(route.market, "completion_current", lambda proof: False)(live.completion.proof) is not True):
                        raise ValueError("retry no longer supports frozen FOK")
                    prior = actuals[0]
                    if route.dex.name=="QuickSwap" and json.loads(actions[0]["intent"]).get("owner_cost")==str(QUICKSWAP_NETWORK_USDT):
                        cost = QUICKSWAP_NETWORK_USDT
                    elif prior.valuation is None and prior.fees:
                        fee_rate = getattr(route.market, "native_fee_bound", None)
                        if fee_rate is None:
                            raise ValueError("retry fee valuation unavailable")
                        cost = fee_rate(prior)
                    else:
                        cost = prior.extra_cost
                    if (not _money(cost) or retry.cash_floor + live.second.cash_floor - cost <= route.policy.threshold):
                        raise ValueError("retry not profitable after prior fee")
                    position = self._remaining(trade,route,live,retry.requirements+live.second.requirements,actuals)
                    if position is None:
                        raise ValueError("retry exceeds reservation")
                    outcome = self._send_dex(route,trade["id"],retry,position,min(retry.expires,fresh.expires,position.expires),1,fresh)
                    if outcome == "PAUSED":
                        return self._finish(route,trade,"FAILED",actuals,actions)
                    return outcome
                except Exception:
                    # No principal exposure after a canonical revert; do not retry an uncertain claim.
                    if len(self.journal.actions(trade["id"]))>len(actions):
                        return "UNKNOWN"
                    return self._finish(route,trade,"FAILED",actuals,actions)
        except Exception:
            return "BLOCKED"
        finally:
            self._gate.release()

    def _finish(self, route, trade, state, actuals, actions):
        identity = trade["id"]
        realized = None
        if state == "COMPLETE":
            if all(a.realized is not None for a in actuals):
                realized = sum(a.realized for a in actuals)
            elif route.dex.name == "NetSwap" and hasattr(route.dex,"value_pair"):
                swaps = [a for a,row in zip(actuals,actions) if row["venue"]=="NetSwap"]
                success = next(a for a in swaps if a.status=="success")
                realized, valuation = route.dex.value_pair(success,actuals[-1])
                if realized is not None and len(swaps)==2:
                    failed = next(a for a in swaps if a.status=="failed")
                    if valuation and "vwap_usdt" in valuation and all(k=="METIS" for k,v in failed.fees):
                        realized -= sum(v for k,v in failed.fees)*Decimal(valuation["vwap_usdt"])
                    elif failed.realized is not None:
                        realized += failed.realized
                    else:
                        realized = None
        disposition = {"outcome":state,"observed":[a.record() for a in actuals],
                       "pnl_quality":"exact" if realized is not None else "unknown"}
        # The owner fixes the USD cost per Polygon attempt, not the actual
        # on-chain POL fee. Never label this estimate as realized USD profit.
        if route.dex.name=="QuickSwap" and state in ("COMPLETE","FAILED") and realized is None:
            swaps = [(a,row) for a,row in zip(actuals,actions) if row["venue"]=="QuickSwap"]
            market = [a for a,row in zip(actuals,actions) if row["venue"]=="KuCoin"]
            if (swaps and len(actuals)==len(actions)==len(swaps)+len(market)
                    and all(json.loads(row["intent"]).get("owner_cost")==str(QUICKSWAP_NETWORK_USDT)
                            and a.valuation is None and a.realized is None for a,row in swaps)
                    and all(a.realized is not None for a in market)):
                estimate = sum(a.cash-QUICKSWAP_NETWORK_USDT for a,row in swaps)+sum(a.realized for a in market)
                disposition.update(pnl_quality="owner-estimated", estimated_pnl=str(estimate))
        self.journal.finish(identity,state,realized,disposition)
        try:self.on_finish(trade,state,realized)
        except Exception:pass
        if state!="INCOMPLETE":
            self.balances.invalidate(self._resources(trade))
            self.balances.settle(identity,route.name,"success" if state=="COMPLETE" else "failure",reconciled=True)
        # A definitive result triggers fresh diagnostic observations. Failure
        # leaves the cache empty; no subsequent admission uses these as funds.
        if state!="INCOMPLETE" and state!="ABORTED":
            try:
                self._position(route,self._resources(trade))
                self._account_due=self.clock()+min(r.balance_interval for r in self._routes.values())
                self._dex_due[route.name]=self.clock()+route.balance_interval
            except Exception:
                self.last_available={}
                self.observed_at.clear()
                self._account_due=0
                self._dex_due[route.name]=0
        self._live.pop(identity,None)
        return state
