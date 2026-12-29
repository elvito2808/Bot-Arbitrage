"""Fixed read-only operations on F05 worker projections and managed histories."""
from datetime import date
from control_protocol import NETSWAP, packet
from telemetry_reader import read_worker, current
from telemetry_writer import FILE
from telemetry_schema import integer
from finance_schema import MODES, ROUTES, STATES, MAX_BALANCE_HISTORY, BALANCE_PAGE, balance_frame, opportunity, MAX_OPPORTUNITIES, MAX_ASSETS
from finance_history import History

OPS=("finance_live","balance_history","latest_balance","trade_history","trade_summary","completed_trade_summary")
def day(value):
    if value is None:return None
    if not isinstance(value,str) or len(value)!=10 or date.fromisoformat(value).isoformat()!=value:raise ValueError("Invalid date")
    return value


class FinanceReader:
    def __init__(self,broker,*,read=read_worker,identity=None,history=None):
        self.broker,self.read=broker,read
        if identity is None:
            from settings_store import applied_identity
            identity=applied_identity
        self.identity=identity
        self.history=history or History(clock=broker.clock)

    def live(self):
        before=self.broker.status(NETSWAP);stamp=self.broker.clock()
        opportunities=[];balance=None;observed=False
        try:
            data=self.read(NETSWAP,FILE)
            if current(before,data,NETSWAP,stamp,self.identity(NETSWAP)) and before["mode"] in MODES:
                observed=True
                raw=data["opportunities"]
                if not isinstance(raw,list) or len(raw)>MAX_OPPORTUNITIES:raise ValueError()
                opportunities=[opportunity(x) for x in raw]
                if data["balance"] is not None:
                    balance=balance_frame(data["balance"])
                    if balance["mode"]!=before["mode"]:raise ValueError()
        except Exception:
            observed=False;opportunities=[];balance=None
        after=self.broker.status(NETSWAP);now=self.broker.clock()
        if before["revision"]!=after["revision"]:
            observed=False;opportunities=[];balance=None
        opportunities=[o for o in opportunities if o["at"]<=now<o["expires_at"]]
        if balance and not balance["at"]<=now<balance["expires_at"]:balance=None
        return dict(result="success",mode=after["mode"] if after["mode"] in MODES else None,state=after["state"],
                    server_time=now,observed=observed,opportunities=opportunities,balance=balance)

    def balance_history(self,mode,page):
        rows=[];available=False
        try:
            data=self.read(NETSWAP,FILE);raw=data.get("balance_history",[])
            if data["worker_id"]!=NETSWAP or data["schema_version"]!=1 or not isinstance(raw,list) or len(raw)>MAX_BALANCE_HISTORY*2:raise ValueError()
            rows=[balance_frame(r) for r in raw]
            rows=sorted((r for r in rows if r["mode"]==mode and r["at"]<=self.broker.clock()),key=lambda x:x["at"],reverse=True)
            available=True
        except Exception:rows=[]
        stored=None
        if mode=="Dry-Run":
            try:stored=self.history.inventory()
            except Exception:pass
        return dict(result="success",mode=mode,available=available,page=page,more=len(rows)>(page+1)*BALANCE_PAGE,
                    frames=rows[page*BALANCE_PAGE:(page+1)*BALANCE_PAGE],stored_inventory=stored)

    def latest_balance(self,mode):
        # Historical display snapshot only; no active Worker or RPC required.
        # The shared publisher writes both modes under the service account.
        try:
            from telemetry_schema import finite
            data=self.read(NETSWAP,FILE)
            if data["worker_id"]!=NETSWAP or data["schema_version"]!=1:raise ValueError()
            raw=data.get("stored_balances",{}).get(mode)
            frame=balance_frame(raw) if raw is not None else None
            sampled=data.get("balance_sampled_at",{}).get(mode)
            if frame is not None and (frame["mode"]!=mode or not finite(sampled) or not frame["at"]<=sampled<=self.broker.clock()):raise ValueError()
            return dict(result="success",mode=mode,frame=frame,sampled_at=sampled if frame else None)
        except Exception:return {"result":"unavailable"}

    def dispatch(self,m):
        action=m.get("action")
        if action=="finance_live" and set(m)=={"action"}:return self.live()
        mode=m.get("mode")
        if mode not in MODES:raise ValueError("Unknown mode")
        if action=="balance_history" and set(m)=={"action","mode","page"} and integer(m["page"],5):return self.balance_history(mode,m["page"])
        if action=="latest_balance" and set(m)=={"action","mode"}:return self.latest_balance(mode)
        if action in ("trade_summary","completed_trade_summary") and set(m)=={"action","mode"}:
            try:return self.history.totals(mode,completed_only=True) if action=="completed_trade_summary" else self.history.totals(mode)
            except Exception:return {"result":"unavailable"}
        if action=="trade_history" and set(m)=={"action","mode","route","state","before","since","until"}:
            route,state,before=m["route"],m["state"],m["before"]
            since,until=day(m["since"]),day(m["until"])
            if route not in ("all",*ROUTES) or state not in ("all",*STATES) or before is not None and (not integer(before) or before<1) or since and until and since>until:raise ValueError("Invalid history filter")
            try:return self.history.page(mode,route,state,before,since,until)
            except Exception:return {"result":"unavailable"}
        raise ValueError("Invalid financial operation")
