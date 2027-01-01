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
        self.last_balance={}
        self.next_balance={}
        self.last_opportunity={}
        self.versions=versions
        self.modes={NETSWAP:settings.mode,QUICKSWAP:settings.mode}
        from threading import Lock
        self.mode_lock=Lock()
        self.cycle_records={}
        self.market_status={}
        self.market_issues={}
        from logging_utils import SharedMetisCycleLog
        active={stable:route for stable,route in (("m.USDT",settings),("m.USDC",settings.usdc))
                if route is not None and route.enabled}
        self.metis_report=SharedMetisCycleLog({stable:route.amount for stable,route in active.items()},
                            min((route.interval for route in active.values()),default=settings.interval))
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
        try:self.flush_logs(force=True)
        except Exception:pass
        self.quick_sink.close()
        for pair in self.loggers.values():
            for adapter in pair:
                for handler in tuple(adapter.logger.handlers):
                    adapter.logger.removeHandler(handler)
                    handler.close()

    def flush_logs(self, *, force=False):
        if "METIS" in self.loggers:
            self.metis_report.flush(self.loggers["METIS"][0],force=force)

    def cycle_started(self,name,number,amount,mode,generation=None):
        worker=QUICKSWAP if name=="ORBS/USDC.e" else NETSWAP
        # The same publisher reflects the actual selected Worker mode, not the
        # shared host's Normal capability.
        if hasattr(self,"modes"):
            with self.mode_lock:
                if self.modes[worker]!=mode:
                    self.modes[worker]=mode
                    # Do not keep a financial opportunity evaluated in the previous mode.
                    if worker==NETSWAP:
                        finance.clear()
                    else:finance.clear(market(name))
                    sink=self.sink(name)
                    if sink:sink.send("config",(mode,self.versions[worker]))
        self.cycle_records[name]=dict(number=number,amount=amount,mode=mode,generation=generation,started=monotonic(),dex={},cex={},directions={})

    def market_price(self,name,side,value):
        record=self.cycle_records.get(name)
        if record is not None:record["cex"][side]=value

    def market_frame(self,name,frame):
        self.market_price(name,"buy",frame.buy.gross/frame.amount)
        self.market_price(name,"sell",frame.sell.gross/frame.amount)

    def quote(self,name,q,request,cache,validity):
        record=self.cycle_records.get(name)
        if record is not None:
            record["dex"]={"buy":q.buy_price,"sell":q.sell_price}
            if name=="ORBS/USDC.e" and type(q.buy) is int and type(q.sell) is int and type(q.amount) is int and q.amount>0:
                from owner_pricing import QUICKSWAP_NETWORK_USDT
                volume=Decimal(q.amount)/10**18
                cost=Decimal(q.buy)/10**6+QUICKSWAP_NETWORK_USDT
                proceeds=Decimal(q.sell)/10**6-QUICKSWAP_NETWORK_USDT
                record["dex_final"]=dict(buy=cost/volume,sell=proceeds/volume,buy_total=cost,sell_total=proceeds)
            record["block"]=q.block
            if isinstance(q.block,str) and q.block.startswith("0x"):
                try:record["block"]=int(q.block,16)
                except ValueError:pass
        sink=self.sink(name)
        if not sink:return
        polygon=name=="ORBS/USDC.e"
        if polygon:
            row=dict(venue="DEX",base="ORBS",quote="USDC.e",amount=atomic_text(q.amount,18),
                buy_price=str(q.buy_price),sell_price=str(q.sell_price),buy_cost=atomic_text(q.buy,6),
                sell_revenue=atomic_text(q.sell,6),reserve_base=atomic_text(q.reserve_base,18),
                reserve_quote=atomic_text(q.reserve_quote,6),fee_bps=30,block=q.block,block_hash=q.anchor,
                observed_at=q.timestamp,expires_at=q.expires,latency_ms=None,router="matched" if q.router_matched else "reserve_calculation")
            from owner_pricing import QUICKSWAP_NETWORK_USDT
            row=telemetry.final_prices(row,"quickswap_fixed_network",
                     buy=Decimal(row["buy_cost"])+QUICKSWAP_NETWORK_USDT,
                     sell=Decimal(row["sell_revenue"])-QUICKSWAP_NETWORK_USDT)
            sink.send("quote",quote(row))
            if q.cached_fallback:
                # The original observation time/expiry above is unchanged.
                # A usable cached price is not a successful live RPC read.
                sink.send("health",observation("RPC","failed",time(),reason="transport_failed",source="quote_cycle"))
                _event(sink,"rpc_failed",q.block,route=name,stage="dex_quote",detail="transport_failed")
                if name in self.loggers:
                    self.loggers[name][0].warning("RPC transport_failed; using unexpired cached DEX quote (block=%s)",q.block)
                notify.health("QuickSwap","Read failed")
            else:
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
        if ok:
            # Successful network read is not proof of a usable full-volume price.
            self.market_issues.pop((symbol,None),None)
        sink.send("health",observation("KuCoin","success" if ok else "failed",at,
                  latency_ms=duration,reason=reason,source="price_producer"))
        _event(sink,"cex_ok" if ok else "cex_failed",route=symbol,stage=stage,duration_ms=duration,
               **({} if ok else {"detail":reason if reason in ("rate_limited","timeout") else "unavailable"}))
        notify.health("KuCoin","Read succeeded" if ok else "Read failed")

    def market_failure(self,symbol,stage,reason,detail,amount,side):
        # Both codes are fixed classifications from the public producer.
        self.market_issues[symbol,amount]=reason
        name="ORBS/USDC.e" if symbol=="ORBS-USDT" else "METIS"
        sink=self.sink(name)
        _event(sink,"cex_price_failed",route=symbol,stage=stage,detail=detail)
        if name in self.loggers:
            self.loggers[name][0].error("KuCoin %s: %s (%s; amount=%s, side=%s)",
                symbol,reason,stage,amount if amount is not None else "all",
                side if side is not None else "both")

    def market_publish_failed(self,symbol):
        sink=self.sink("ORBS/USDC.e" if symbol=="ORBS-USDT" else "METIS")
        if sink:sink.send("invalidate_quotes","KuCoin")
        self.market_failure(symbol,"publish","cache_write_failed","storage",None,None)
        _event(sink,"cache_publish_failed",route=symbol,stage="publish",detail="storage")

    def market_frames(self,symbol,frames):
        name="ORBS/USDC.e" if symbol=="ORBS-USDT" else "METIS"
        sink=self.sink(name)
        if not sink:return
        sink.send("invalidate_quotes","KuCoin")
        if not frames:
            if self.market_status.get(symbol) and not any(key[0]==symbol for key in self.market_issues):
                _event(sink,"cex_price_failed",route=symbol,stage="kucoin_price",detail="no_usable_price")
            return
        for frame in frames:
            self.market_issues.pop((symbol,frame.amount),None)
            row=dict(venue="KuCoin",base=frame.symbol.split("-")[0],quote="USDT",amount=str(frame.amount),
                buy_price=str(frame.buy.gross/frame.amount),sell_price=str(frame.sell.gross/frame.amount),
                buy_cost=str(frame.buy.gross),sell_revenue=str(frame.sell.gross),reserve_base=None,reserve_quote=None,
                fee_bps=None,block=None,block_hash=None,observed_at=frame.received,expires_at=frame.expires,
                latency_ms=None,router="not_applicable")
            row=telemetry.final_prices(row,"kucoin_fee",buy=frame.buy.net_total,sell=frame.sell.net_total)
            sink.send("quote",quote(row))

    def _notice(self,name,side,amount,profit,threshold):
        now=monotonic()
        key=name,side
        if profit is not None and profit>threshold and now>=self.last_opportunity.get(key,0):
            self.last_opportunity[key]=now+15
            notify.emit("opportunity",text=f"{name} {side} amount={amount} estimate={profit} USDT")

    def normal(self,name,side,policy,dex,market_plan,profit,clock):
        record=self.cycle_records.get(name)
        if record is not None:
            record["directions"][side]=dict(estimate=profit,bounded=profit,threshold=policy.threshold,
                funding="checked on admission",decision="candidate" if profit>policy.threshold else "below_threshold")
            first,second=(dex,market_plan) if side=="buy" else (market_plan,dex)
            record["directions"][side]["totals"]=(-first.cash_floor,second.cash_floor,profit)
        if not hasattr(self,"modes") or self.modes[NETSWAP]=="Normal":
            finance.normal(name,side,policy,dex,market_plan,profit,clock)
        self._notice(name,side,policy.amount,profit,policy.threshold)

    def paper(self,name,side,buy,sell,result,threshold,clock):
        record=self.cycle_records.get(name)
        if record is not None:
            eligible=result.bounded_profit if result.bounded_profit is not None else result.estimated_profit
            record["directions"][side]=dict(estimate=result.estimated_profit,bounded=result.bounded_profit,
                threshold=threshold,funding=result.funding,decision="unavailable" if eligible is None else
                "below_threshold" if eligible<=threshold else "candidate" if result.funding=="sufficient" else "not_funded")
            if result.estimated_profit is not None:
                record["directions"][side]["totals"]=(buy.gross+buy.observed_cost,sell.gross-sell.observed_cost,result.estimated_profit)
        if not hasattr(self,"modes") or self.modes[NETSWAP]=="Dry-Run":
            finance.paper(name,side,buy,sell,result,threshold,clock)
        self._notice(name,side,buy.target,result.estimated_profit,threshold)

    def decision(self,name,side,state):
        record=self.cycle_records.get(name)
        if record is not None and side in record["directions"]:record["directions"][side]["decision"]=state
        decisions={"PENDING":"admitted","BUSY":"blocked","INSUFFICIENT":"insufficient_funds",
                   "STALE":"expired","DISARMED":"blocked","BELOW_THRESHOLD":"below_threshold",
                   "BLOCKED":"preflight_blocked","UNKNOWN":"blocked","PAUSED":"blocked"}
        value=decisions.get(state,state)
        from finance_schema import DECISIONS
        if value in DECISIONS and (not hasattr(self,"modes") or self.modes[NETSWAP]==self.modes[QUICKSWAP if name=="ORBS/USDC.e" else NETSWAP]):
            finance.update(name,side,value,"insufficient" if state=="INSUFFICIENT" else None)

    def failure(self,name,number,stage,detail):
        sink=self.sink(name)
        _event(sink,"cycle_failed",route=name,cycle=number,stage=stage,detail=detail,outcome="ERROR")
        if name in self.loggers:self.loggers[name][0].error("Cycle %s %s: %s (%s)",number,name,stage,detail)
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
            record=self.cycle_records.pop(name,None)
            if record is not None and name in ("METIS","METIS/m.USDC"):
                record["outcome"]=result
                stable="m.USDT" if name=="METIS" else "m.USDC"
                self.metis_report.add(self.loggers["METIS"][0],stable,record)
            elif record is not None and name=="ORBS/USDC.e":
                from logging_utils import quickswap_cycle_log,CycleCapture
                issue=None
                if result=="SKIP" and stage=="kucoin_price":
                    issues=getattr(self,"market_issues",{})
                    issue=issues.get(("ORBS-USDT",None)) or issues.get(("ORBS-USDT",record["amount"]))
                    issue=issue or "no_current_valid_frame"
                capture=CycleCapture(logger,lambda lines:_event(sink,"cycle_report",route=name,cycle=number,stage=stage,outcome=outcome,lines=lines))
                quickswap_cycle_log(capture,record,outcome,stage,market_issue=issue)
                capture.finish()
            else:logger.info("Cycle %s %s: %s (%s, %.0f ms)",number,name,outcome,stage,duration)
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
        # Stored balance snapshots are per account mode, not dependent on
        # NetSwap being enabled or on the NetSwap-selected mode. Never query
        # a provider here. Real and paper data must never be merged.
        for mode in ("Normal","Dry-Run"):
            try:self._balance_for_mode(workers,mode)
            except Exception:pass  # presentation cannot drain or stop the engine

    def _balance_for_mode(self,workers,mode):
        now=monotonic()
        interval=min(self.settings.balance_interval,self.quick["qs_balance_interval"])
        if mode=="Normal":
            if not self.coordinator:return
            c=self.coordinator
            if not c._gate.acquire(blocking=False):return
            try:values,stamps=dict(c.last_available),dict(c.observed_at)
            finally:c._gate.release()
            def ttl(r):
                return self.quick["qs_balance_interval"] if r.venue=="QUICKSWAP" else interval if r.venue=="KUCOIN" else self.settings.balance_interval
            values={r:v for r,v in values.items() if r in stamps and stamps[r]<=now<stamps[r]+ttl(r)}
            if not values:
                if mode in self.last_balance and self.modes[NETSWAP]==mode:finance.clear_balance()
                self.last_balance.pop(mode,None)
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
            if signature==self.last_balance.get(mode) and now<self.next_balance.get(mode,0):return
            ttl=expiry-now
        else:
            paper=next((w for w in workers if hasattr(w,"ledger")),None)
            if paper is None:return
            data=paper.ledger.inventory()
            signature=data
            if signature==self.last_balance.get(mode) and now<self.next_balance.get(mode,0):return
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
        row=balance_frame(dict(id=uuid4().hex,mode=mode,at=wall-(now-observed),
                               expires_at=wall+ttl,rows=rows))
        telemetry.send("balance",row)
        self.last_balance[mode]=signature;self.next_balance[mode]=now+min(interval,1800)
        if self.modes[NETSWAP]==mode:notify.emit("balance",values=notify.paper(data))
