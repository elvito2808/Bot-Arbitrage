"""Non-blocking, allowlisted panel/notification projection of the shared runtime."""
from decimal import Decimal
from pathlib import Path
import os
from time import time, monotonic
from uuid import uuid4

from control_protocol import NETSWAP, QUICKSWAP
from telemetry_writer import Publisher, atomic_text
from telemetry_schema import quote, observation
from finance_schema import ASSETS, balance_frame, market, money
import telemetry_writer as telemetry
import finance_publish as finance
import notify_events as notify


def _event(sink,code,block=None,**details):
    if sink:sink.send("event",dict(id=uuid4().hex,at=time(),code=code,block=block,**details))


class Projection:
    def __init__(self,state,settings,quick,versions,manager,coordinator):
        self.settings,self.quick,self.manager,self.coordinator=settings,quick,manager,coordinator
        self.loggers={}
        self.last_balance=None
        self.next_balance=0
        self.last_opportunity={}
        self.market_status={}
        self.manager.observer=self
        directory=Path(state)/"shared-quickswap"
        directory.mkdir(mode=0o700,exist_ok=True)
        if directory.is_symlink() or directory.stat().st_uid!=os.geteuid() or directory.stat().st_mode&0o077:
            raise ValueError("Invalid QuickSwap projection directory")
        self.quick_sink=Publisher(directory,QUICKSWAP)
        telemetry.send("config",(settings.mode,versions[NETSWAP]))
        self.quick_sink.send("config",(settings.mode,versions[QUICKSWAP]))
        if coordinator:
            coordinator.on_finish=self.finish
            self.quick_sink.send("permissions","verified")
            telemetry.send("permissions","verified")

    def sink(self,name):
        return self.quick_sink if name=="ORBS/USDC.e" else telemetry._sink

    def close(self):
        self.manager.observer=None
        self.quick_sink.close()
        for pair in self.loggers.values():
            for adapter in pair:
                for handler in tuple(adapter.logger.handlers):
                    adapter.logger.removeHandler(handler)
                    handler.close()

    def quote(self,name,q,request,cache,validity):
        sink=self.sink(name)
        if not sink:return
        polygon=name=="ORBS/USDC.e"
        if polygon:
            row=dict(venue="DEX",base="ORBS",quote="USDC.e",amount=atomic_text(q.amount,18),
                buy_price=str(q.buy_price),sell_price=str(q.sell_price),buy_cost=atomic_text(q.buy,6),
                sell_revenue=atomic_text(q.sell,6),reserve_base=atomic_text(q.reserve_base,18),
                reserve_quote=atomic_text(q.reserve_quote,6),fee_bps=30,block=q.block,block_hash=q.anchor,
                observed_at=q.timestamp,expires_at=q.expires,latency_ms=None,router="matched")
            sink.send("quote",quote(row))
            sink.send("health",observation("RPC","success",time(),chain_id=137,block=q.block,source="quote_cycle"))
            _event(sink,"quote",q.block)
            notify.health("QuickSwap","Read succeeded")

    def market_read(self,symbol,ok,reason,at,duration,stage):
        # Shared producer reports actual public reads, not cache expiry or
        # dashboard polling. Connection state and price availability are distinct.
        name="ORBS/USDC.e" if symbol=="ORBS-USDT" else "METIS"
        sink=self.sink(name)
        if not sink:return
        self.market_status[symbol]=ok
        sink.send("health",observation("KuCoin","success" if ok else "failed",at,
                  latency_ms=duration,reason=reason,source="price_producer"))
        _event(sink,"cex_ok" if ok else "cex_failed",route=symbol,stage=stage,duration_ms=duration,
               **({} if ok else {"detail":reason if reason in ("rate_limited","timeout") else "unavailable"}))
        notify.health("KuCoin","Read succeeded" if ok else "Read failed")

    def market_publish_failed(self,symbol):
        sink=self.sink("ORBS/USDC.e" if symbol=="ORBS-USDT" else "METIS")
        if sink:sink.send("invalidate_quotes","KuCoin")
        _event(sink,"cache_publish_failed",route=symbol,stage="publish",detail="storage")

    def market_frames(self,symbol,frames):
        name="ORBS/USDC.e" if symbol=="ORBS-USDT" else "METIS"
        sink=self.sink(name)
        if not sink:return
        sink.send("invalidate_quotes","KuCoin")
        if not frames:
            if self.market_status.get(symbol):
                _event(sink,"cex_price_failed",route=symbol,stage="kucoin_price",detail="no_usable_price")
            return
        for frame in frames:
            row=dict(venue="KuCoin",base=frame.symbol.split("-")[0],quote="USDT",amount=str(frame.amount),
                buy_price=str(frame.buy.gross/frame.amount),sell_price=str(frame.sell.gross/frame.amount),
                buy_cost=str(frame.buy.gross),sell_revenue=str(frame.sell.gross),reserve_base=None,reserve_quote=None,
                fee_bps=None,block=None,block_hash=None,observed_at=frame.received,expires_at=frame.expires,
                latency_ms=None,router="not_applicable")
            sink.send("quote",quote(row))

    def _notice(self,name,side,amount,profit,threshold):
        now=monotonic()
        key=name,side
        if profit is not None and profit>threshold and now>=self.last_opportunity.get(key,0):
            self.last_opportunity[key]=now+15
            notify.emit("opportunity",text=f"{name} {side} amount={amount} estimate={profit} USDT")

    def normal(self,name,side,policy,dex,market_plan,profit,clock):
        finance.normal(name,side,policy,dex,market_plan,profit,clock)
        self._notice(name,side,policy.amount,profit,policy.threshold)

    def paper(self,name,side,buy,sell,result,threshold,clock):
        finance.paper(name,side,buy,sell,result,threshold,clock)
        self._notice(name,side,buy.target,result.estimated_profit,threshold)

    def decision(self,name,side,state):
        decisions={"PENDING":"admitted","BUSY":"blocked","INSUFFICIENT":"insufficient_funds",
                   "STALE":"expired","DISARMED":"blocked","BELOW_THRESHOLD":"below_threshold",
                   "BLOCKED":"preflight_blocked","UNKNOWN":"blocked","PAUSED":"blocked"}
        value=decisions.get(state,state)
        from finance_schema import DECISIONS
        if value in DECISIONS:finance.update(name,side,value,"insufficient" if state=="INSUFFICIENT" else None)

    def failure(self,name,number,stage,detail):
        sink=self.sink(name)
        _event(sink,"cycle_failed",route=name,cycle=number,stage=stage,detail=detail,outcome="ERROR")
        if name in self.loggers:self.loggers[name][0].warning("Cycle %s %s: %s (%s)",number,name,stage,detail)
        if stage=="dex_quote":
            reason=detail if detail in ("rate_limited","timeout","transport_failed","invalid_response","wrong_chain") else "quote_failed"
            if sink:sink.send("health",observation("RPC","failed",time(),reason=reason,source="quote_cycle"))
            notify.health("QuickSwap" if name=="ORBS/USDC.e" else "Metis","Read failed")

    def cycle(self,name,result,number,duration,stage):
        sink=self.sink(name)
        from telemetry_schema import EVENT_DETAIL
        outcome=result if result in EVENT_DETAIL["outcome"] else "UNKNOWN"
        code="cycle_failed" if result=="ERROR" else "cycle_skipped" if result=="SKIP" else "cycle_disabled" if result=="DISABLED" else "cycle_ok"
        _event(sink,code,route=name,cycle=number,stage=stage,outcome=outcome,duration_ms=max(0,duration))
        if result=="SKIP" and stage=="kucoin_price":
            _event(sink,"cache_unavailable",route=name,cycle=number,stage=stage,detail="no_usable_price")
        if name in self.loggers:
            logger,trades=self.loggers[name]
            if result in ("ERROR","UNKNOWN","INCOMPLETE"):
                logger.warning("Cycle %s %s: %s (%s)",number,name,result,stage)
            elif result=="filled_dry_run":trades.info("Hypothetical fill recorded in paper journal")
            else:logger.debug("Cycle %s %s: %s (%.0f ms)",number,name,result,duration)
        if result in ("SKIP","DISABLED","ERROR"):
            finance.clear(market(name))
        if result=="DISABLED" and name=="ORBS/USDC.e" and sink:
            sink.send("clear",None)
            sink.send("health",observation("RPC","disabled",time(),reason="disabled"))
        elif result in ("PENDING","RETRY_WAIT","UNKNOWN","INCOMPLETE"):
            _event(sink,"execution_failed" if result in ("UNKNOWN","INCOMPLETE") else "execution_ok",route=name,cycle=number,stage="execution",outcome=outcome)
        elif result=="filled_dry_run":
            _event(sink,"execution_ok",route=name,cycle=number,stage="execution",outcome=outcome)

    def finish(self,trade,state,pnl):
        if trade["worker"] in self.loggers:
            self.loggers[trade["worker"]][1].info("Recorded trade %s status=%s PnL USDT=%s",trade["id"],state,pnl if pnl is not None else "Unknown")
        notify.emit("shared_trade",identity=trade["id"],pair=trade["worker"],status=state,
                    pnl=None if pnl is None else str(pnl))
        _event(self.sink(trade["worker"]),"execution_ok" if state=="COMPLETE" else "execution_failed")

    def balance(self,workers):
        # Observe only existing in-memory snapshots or the paper ledger;
        # never perform extra provider queries from the publisher.
        now=monotonic()
        interval=min(self.settings.balance_interval,self.quick["qs_balance_interval"])
        if self.coordinator:
            c=self.coordinator
            if not c._gate.acquire(blocking=False):return
            try:values,stamps=dict(c.last_available),dict(c.observed_at)
            finally:c._gate.release()
            def ttl(r):
                return self.quick["qs_balance_interval"] if r.venue=="QUICKSWAP" else interval if r.venue=="KUCOIN" else self.settings.balance_interval
            values={r:v for r,v in values.items() if r in stamps and stamps[r]<=now<stamps[r]+ttl(r)}
            if not values:
                if self.last_balance is not None:finance.clear_balance()
                self.last_balance=None
                return
            observed=min(stamps[r] for r in values)
            expiry=min(stamps[r]+ttl(r) for r in values)
            aliases={v.upper():v for v in ASSETS}
            data={}
            for r,value in values.items():
                venue=aliases.get(r.venue)
                if venue:
                    asset=next((x for x in ASSETS[venue] if x.upper()==r.asset),None)
                    if asset:data.setdefault(venue,{})[asset]=value
            signature=(values,{r:stamps[r] for r in values})
            if signature==self.last_balance:return
            ttl=expiry-now
        else:
            data=workers[0].ledger.inventory()
            signature=data
            if signature==self.last_balance and now<self.next_balance:return
            observed=now;ttl=interval
        rows=[]
        for venue,assets in data.items():
            for asset,value in assets.items():
                reserve=(max(self.settings.reserve,self.settings.usdc.reserve if self.settings.usdc else Decimal(0))
                 if (venue,asset)==("NetSwap","METIS") else Decimal(self.quick["qs_reserve"]) if
                 (venue,asset)==("QuickSwap","POL") else None)
                rows.append(dict(venue=venue,asset=asset,available=money(value),held=None,
                                 protected=None if reserve is None else money(reserve),
                                 reserve_low=None if reserve is None else Decimal(value)<reserve))
        if not rows:return
        wall=time()
        row=balance_frame(dict(id=uuid4().hex,mode=self.settings.mode,at=wall-(now-observed),
                               expires_at=wall+ttl,rows=rows))
        telemetry.send("balance",row)
        self.last_balance=signature;self.next_balance=now+interval
        notify.emit("balance",values=notify.paper(data))
