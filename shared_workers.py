"""Independent normal and paper cycles consuming only the shared price cache."""
from decimal import Decimal
from time import monotonic

from arbitrage import BalanceSnapshot, Evidence, Leg, ZERO, evaluate, _money
from network_read import read_budget
from kucoin.transport import Unavailable
from rpc import RpcError


class NormalWorker:
    def __init__(self,route,coordinator,*,logger=None):
        self.route,self.coordinator,self.logger=route,coordinator,logger
        self.last=()
        self.stop_requested=lambda:False

    def tick(self):
        route=self.route
        if self.coordinator.pending(route):
            return self.coordinator.advance(route)
        if not route.enabled or self.stop_requested() or route.active() is not True:
            return "DISABLED"
        observations=[]
        self.last=()
        quote=route.dex.observe(None)
        self.coordinator.observe_liquidity(route,quote)
        for side in ("buy","sell"):
            try:
                # The DEX observation precedes cache access. No public exchange
                # request is initiated here, even when the frame is absent.
                market=route.market.plan("sell" if side=="buy" else "buy",route.policy.amount)
                # Even when an account cannot fund a trade, retain the two
                # independently observed prices; only a verified bounded plan
                # may enter the coordinator.
                observations.append((side,quote.buy_price if side=="buy" else quote.sell_price,market.display_price,None))
                dex=route.dex.plan(side,route.policy.amount,quote=quote)
                profit=dex.cash_floor+market.cash_floor
                observations[-1]=(side,dex.display_price,market.display_price,profit)
                if profit>route.policy.threshold:
                    outcome=self.coordinator.start(route,side,dex,market)
                    self.last=tuple(observations)
                    if outcome not in ("BUSY","BELOW_THRESHOLD","STALE","INSUFFICIENT","DISARMED"):
                        return outcome
                    if outcome=="BUSY":
                        # Still assess the other direction independently.
                        continue
            except (Unavailable,RpcError,OSError,ArithmeticError,ValueError,TypeError):
                continue
        self.last=tuple(observations)
        return "OBSERVED" if observations else "SKIP"

    def run(self,stop):
        self.stop_requested=stop.is_set
        while not stop.is_set():
            start=self.coordinator.clock()
            try:
                self.tick()
            except (RuntimeError,OSError,ValueError,ArithmeticError,TypeError):
                self.last=()
                self.coordinator.observe_liquidity(self.route,None)
            # This refresh is centralized, nonblocking on concurrent financial
            # execution, and never a prerequisite for observing the other DEX.
            if not stop.is_set():
                self.coordinator.refresh_observation(self.route)
            stop.wait(max(0,self.route.interval-(self.coordinator.clock()-start)))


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

    def tick(self):
        if self.enabled() is not True:
            return "DISABLED"
        q=self.observe()
        frame=self.cache.read(self.request,validity=self.validity)
        if frame is None:
            self.last=()
            return "SKIP"
        records=[]
        for side in ("buy","sell"):
            dex=self.dex_leg(q,side)
            market=paper_market(frame,"sell" if side=="buy" else "buy",self.clock)
            # All paper routes share one atomic inventory, never actual balances.
            now=self.clock()
            snapshots={venue:BalanceSnapshot(values,now,min(dex.expires,market.expires))
                       for venue,values in self.ledger.inventory().items()}
            buy,sell=(dex,market) if side=="buy" else (market,dex)
            result=evaluate(buy,sell,snapshots,self.threshold,clock=self.clock)
            records.append((side,result))
            eligible=(result.bounded_profit if result.bounded_profit is not None else result.estimated_profit)
            if eligible is not None and eligible>self.threshold and result.funding=="sufficient":
                outcome=self.ledger.trade(self.name,side,buy,sell,result,self.threshold,self.clock,
                                          admitted=self.enabled,allow_reset=False)
                if outcome=="filled_dry_run":
                    self.last=tuple(records)
                    return outcome
        self.last=tuple(records)
        return "OBSERVED"

    def run(self,stop):
        while not stop.is_set():
            start=self.clock()
            try:
                with read_budget(self.interval,stop):
                    self.tick()
            except (RuntimeError,OSError,ValueError,ArithmeticError,TypeError):
                self.last=()
            stop.wait(max(0,self.interval-(self.clock()-start)))
