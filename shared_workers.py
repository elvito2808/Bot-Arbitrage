"""Independent normal and paper cycles consuming only the shared price cache."""
from decimal import Decimal
from contextlib import nullcontext
from time import monotonic

from arbitrage import BalanceSnapshot, Evidence, Leg, ZERO, evaluate, _money
from network_read import read_budget
from kucoin.transport import Unavailable
from rpc import RpcError
from network_read import TransportError


def failure_detail(error):
    """Fixed classifications only: never copy provider messages or secrets to the panel."""
    message=str(error).lower()
    if "429" in message or "rate limit" in message:return "rate_limited"
    if "dns resolution" in message:return "dns"
    if "tls verification" in message:return "tls"
    if "timeout" in message or "deadline" in message or "budget" in message:return "timeout"
    if isinstance(error,TransportError):return "transport_failed"
    if isinstance(error,Unavailable):return "insufficient_depth" if "depth" in message else "no_usable_price"
    if isinstance(error,RpcError):
        for phrase,kind in (("wrong chain","wrong_chain"),("unexpected metis chain","wrong_chain"),
                            ("reorganized","reorganized"),("stale","stale_quote"),("expired","stale_quote"),
                            ("router price mismatch","router_mismatch"),("zero liquidity","zero_liquidity"),
                            ("allowance","allowance"),("fee exceeds cap","fee_cap"),
                            ("insufficient","insufficient_balance"),("simulation","simulation_failed")):
            if phrase in message:return kind
        return "invalid_response"
    if isinstance(error,OSError):return "storage"
    if isinstance(error,ArithmeticError):return "arithmetic"
    if isinstance(error,(ValueError,TypeError)):return "invalid_data"
    return "runtime"


def project(worker,method,*args):
    """Best-effort sanitized observations never participate in admission."""
    try:
        observer=getattr(worker,"observer",None)
        if observer is not None:getattr(observer,method)(*args)
    except Exception:pass


class NormalWorker:
    def __init__(self,route,coordinator,*,logger=None):
        self.route,self.coordinator,self.logger=route,coordinator,logger
        self.last=()
        self.stop_requested=lambda:False
        self.read_seconds=None
        self.stop_event=None
        self.cycle_number=0
        self.stage="cycle"

    def tick(self):
        route=self.route
        self.stage="recovery"
        if self.coordinator.pending(route):
            return self.coordinator.advance(route)
        if not route.enabled or self.stop_requested() or route.active() is not True or route.admit() is not True:
            return "DISABLED"
        observations=[]
        self.last=()
        self.stage="dex_quote"
        with read_budget(self.read_seconds,self.stop_event) if self.read_seconds else nullcontext():
            quote=route.dex.observe(None)
        self.coordinator.observe_liquidity(route,quote)
        if getattr(self,"observer",None) is not None:
            project(self,"quote",route.name,quote,route.market.request,route.market.cache,route.market.validity)
        for side in ("buy","sell"):
            try:
                # The DEX observation precedes cache access. No public exchange
                # request is initiated here, even when the frame is absent.
                self.stage="kucoin_price"
                market=route.market.plan("sell" if side=="buy" else "buy",route.policy.amount)
                # Even when an account cannot fund a trade, retain the two
                # independently observed prices; only a verified bounded plan
                # may enter the coordinator.
                observations.append((side,quote.buy_price if side=="buy" else quote.sell_price,market.display_price,None))
                project(self,"market_price",route.name,"sell" if side=="buy" else "buy",market.display_price)
                with read_budget(self.read_seconds,self.stop_event) if self.read_seconds else nullcontext():
                    self.stage="pricing"
                    dex=route.dex.plan(side,route.policy.amount,quote=quote)
                profit=dex.cash_floor+market.cash_floor
                observations[-1]=(side,dex.display_price,market.display_price,profit)
                project(self,"normal",route.name,side,route.policy,dex,market,profit,self.coordinator.clock)
                if profit>route.policy.threshold:
                    self.stage="execution"
                    outcome=self.coordinator.start(route,side,dex,market)
                    self.last=tuple(observations)
                    project(self,"decision",route.name,side,outcome)
                    if outcome not in ("BUSY","BELOW_THRESHOLD","STALE","INSUFFICIENT","DISARMED"):
                        return outcome
                    if outcome=="BUSY":
                        # Still assess the other direction independently.
                        continue
            except (Unavailable,RpcError,OSError,ArithmeticError,ValueError,TypeError) as error:
                project(self,"failure",route.name,self.cycle_number,self.stage,failure_detail(error))
                continue
        self.last=tuple(observations)
        return "OBSERVED" if observations else "SKIP"

    def run(self,stop):
        self.stop_requested=stop.is_set
        self.stop_event=stop
        previous=None
        while not stop.is_set():
            control=getattr(self,"control",None)
            if control is not None:
                desired=control.desired(self.route.name)
                try:pending=self.coordinator.pending(self.route)
                except Exception as error:
                    control.acknowledge(self.route.name,desired,"draining")
                    project(self,"failure",self.route.name,self.cycle_number,"recovery",failure_detail(error))
                    stop.wait(self.route.retry)
                    continue
                if desired["mode"]!="Normal" and not pending:
                    stop.wait(.25)
                    continue
                if desired["revision"]!=previous:
                    previous=desired["revision"]
                    self.cycle_number=0
                    self.last=()
                active=desired["mode"]=="Normal" and desired["run"]
                control.acknowledge(self.route.name,desired,"active" if active else "draining" if pending else "inactive")
                if not active and not pending:
                    stop.wait(.25)
                    continue
            start=self.coordinator.clock()
            self.cycle_number+=1
            self.stage="cycle"
            project(self,"cycle_started",self.route.name,self.cycle_number,self.route.policy.amount,"Normal",previous)
            delay=self.route.interval
            try:
                outcome=self.tick()
                project(self,"cycle",self.route.name,outcome,self.cycle_number,(self.coordinator.clock()-start)*1000,self.stage)
            except (RuntimeError,OSError,ValueError,ArithmeticError,TypeError) as error:
                delay=self.route.retry
                self.last=()
                self.coordinator.observe_liquidity(self.route,None)
                project(self,"failure",self.route.name,self.cycle_number,self.stage,failure_detail(error))
                project(self,"cycle",self.route.name,"ERROR",self.cycle_number,(self.coordinator.clock()-start)*1000,self.stage)
            # This refresh is centralized, nonblocking on concurrent financial
            # execution, and never a prerequisite for observing the other DEX.
            if not stop.is_set():
                self.coordinator.refresh_observation(self.route)
            stop.wait(max(0,delay-(self.coordinator.clock()-start)))


def paper_inventory(values):
    required={"NetSwap":{"METIS","m.USDT"},"QuickSwap":{"ORBS","USDC.e","POL"},
              "KuCoin":{"METIS","ORBS","USDT"}}
    allowed={"NetSwap":{"m.USDC"},"QuickSwap":set(),"KuCoin":{"KCS"}}
    if not isinstance(values,dict) or set(values)!=set(required):
        raise ValueError("explicit three-venue paper inventory required")
    result={}
    for venue,assets in required.items():
        raw=values[venue]
        if not isinstance(raw,dict) or not assets<=set(raw)<=assets|allowed[venue]:
            raise ValueError("paper inventory asset mismatch")
        if any(not isinstance(v,(str,Decimal,int)) or isinstance(v,bool) for v in raw.values()):
            raise ValueError("paper inventory requires decimal amounts")
        result[venue]={k:Decimal(v) for k,v in raw.items()}
        if not all(_money(v) for v in result[venue].values()):
            raise ValueError("invalid paper balances")
    return result


def paper_market(frame,side,clock):
    """Quote-fee paper assumption only; never infer private account deductions."""
    quote=frame.buy if side=="buy" else frame.sell
    if quote.fee_currency!="USDT" or quote.size!=frame.amount:
        raise Unavailable("paper quote-fee assumption not supported")
    base=frame.symbol.split("-")[0]
    required=(("USDT",quote.bound+quote.fee_bound),) if side=="buy" else ((base,frame.amount),)
    return Leg("KuCoin",base,"USDT",side,frame.amount,quote.size,quote.gross,quote.bound,
               quote.fee_usdt,quote.fee_bound,quote.fee_currency,quote.fee,required,"shared public depth",
               frame.published_mono,frame.expires_mono,Evidence.INDICATIVE,
               notes=("paper fee assumption",),source_timestamp=frame.exchange_ms,
               asset_costs=(("USDT",quote.fee),))


class PaperWorker:
    def __init__(self,name,observe,dex_leg,request,cache,ledger,threshold,*,interval=5,validity=15,
                 clock=monotonic,enabled=lambda:True,logger=None):
        self.name,self.observe,self.dex_leg=name,observe,dex_leg
        self.request,self.cache,self.ledger,self.threshold=request,cache,ledger,threshold
        self.interval,self.validity,self.clock,self.enabled,self.logger=interval,validity,clock,enabled,logger
        self.last=()
        self.read_seconds=interval
        self.retry=interval
        self.cycle_number=0
        self.stage="cycle"

    def tick(self):
        if self.enabled() is not True:
            return "DISABLED"
        self.stage="dex_quote"
        q=self.observe()
        project(self,"quote",self.name,q,self.request,self.cache,self.validity)
        self.stage="kucoin_price"
        frame=self.cache.read(self.request,validity=self.validity)
        if frame is None:
            self.last=()
            return "SKIP"
        project(self,"market_frame",self.name,frame)
        records=[]
        for side in ("buy","sell"):
            self.stage="pricing"
            dex=self.dex_leg(q,side)
            market=paper_market(frame,"sell" if side=="buy" else "buy",self.clock)
            # All paper routes share one atomic inventory, never actual balances.
            now=self.clock()
            self.stage="balance"
            snapshots={venue:BalanceSnapshot(values,now,min(dex.expires,market.expires))
                       for venue,values in self.ledger.inventory().items()}
            buy,sell=(dex,market) if side=="buy" else (market,dex)
            self.stage="pricing"
            result=evaluate(buy,sell,snapshots,self.threshold,clock=self.clock)
            records.append((side,result))
            project(self,"paper",self.name,side,buy,sell,result,self.threshold,self.clock)
            eligible=(result.bounded_profit if result.bounded_profit is not None else result.estimated_profit)
            if eligible is not None and eligible>self.threshold and result.funding=="sufficient":
                self.stage="execution"
                outcome=self.ledger.trade(self.name,side,buy,sell,result,self.threshold,self.clock,
                                          admitted=self.enabled,allow_reset=False)
                project(self,"decision",self.name,side,outcome)
                if outcome=="filled_dry_run":
                    self.last=tuple(records)
                    return outcome
        self.last=tuple(records)
        return "OBSERVED"

    def run(self,stop):
        previous=None
        while not stop.is_set():
            control=getattr(self,"control",None)
            if control is not None:
                desired=control.desired(self.name)
                if desired["revision"]!=previous:
                    # Only this route starts a new cycle generation, not the shared
                    # price producer, sibling route, or paper inventory.
                    previous=desired["revision"]
                    self.cycle_number=0
                    self.last=()
                if desired["mode"]=="Normal" and control.normal_capable:
                    stop.wait(.25)
                    continue
                active=desired["mode"]=="Dry-Run" and desired["run"]
                control.acknowledge(self.name,desired,"active" if active else "inactive")
                if not active:
                    stop.wait(.25)
                    continue
            start=self.clock()
            self.cycle_number+=1
            self.stage="cycle"
            project(self,"cycle_started",self.name,self.cycle_number,self.request.amount,"Dry-Run",previous)
            delay=self.interval
            try:
                with read_budget(self.read_seconds,stop):
                    outcome=self.tick()
                    project(self,"cycle",self.name,outcome,self.cycle_number,(self.clock()-start)*1000,self.stage)
            except (RuntimeError,OSError,ValueError,ArithmeticError,TypeError) as error:
                delay=self.retry
                self.last=()
                project(self,"failure",self.name,self.cycle_number,self.stage,failure_detail(error))
                project(self,"cycle",self.name,"ERROR",self.cycle_number,(self.clock()-start)*1000,self.stage)
            stop.wait(max(0,delay-(self.clock()-start)))


def supervise(worker, stop, control, run):
    """Keep the per-route loop recoverable by a new operator generation.

    Unexpected crashes do not restart repeatedly and do not terminate the
    sibling or shared price producer. A fresh explicit command retries only
    the failed loop; any durable exposure goes through the ordinary recovery.
    """
    normal=isinstance(worker,NormalWorker)
    name=worker.route.name if normal else worker.name
    mode="Normal" if normal else "Dry-Run"
    while not stop.is_set():
        try:
            run(stop)
            if stop.is_set():return
            raise RuntimeError("Worker returned before shutdown")
        except Exception as error:
            failed=control.desired(name)
            project(worker,"failure",name,worker.cycle_number,"cycle",failure_detail(error))
            while not stop.is_set():
                desired=control.desired(name)
                if desired["revision"]!=failed["revision"]:break
                if desired["mode"]==mode or not control.normal_capable:
                    control.acknowledge(name,desired,"failed")
                stop.wait(.25)
