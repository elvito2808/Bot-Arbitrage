"""Best-effort bounded, asynchronous projection; never part of order admission."""
from decimal import Decimal, localcontext
import json
import os
from pathlib import Path
import queue
import re
import stat
from tempfile import NamedTemporaryFile
import threading
import time
from uuid import uuid4

from telemetry_schema import event, health, quote, observation, HEX32, HEX64

FILE="dashboard-telemetry.json"
MAX_EVENTS=160
MAX_FILE=524288
BALANCE_DISPLAY_INTERVAL=1800
_sink=None


def atomic(path,data):
    with NamedTemporaryFile("w",dir=path.parent,delete=False,encoding="utf-8") as stream:
        tmp=Path(stream.name)
        try:
            json.dump(data,stream,separators=(",",":"),allow_nan=False)
            stream.flush()
            os.replace(tmp,path)
        finally:
            tmp.unlink(missing_ok=True)


def safe_read(path,owner,maximum=MAX_FILE):
    from control_protocol import unique_object
    parent=path.parent.lstat()
    if not stat.S_ISDIR(parent.st_mode) or parent.st_uid!=owner or parent.st_mode&0o022:
        raise PermissionError("Invalid telemetry directory")
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK|os.O_CLOEXEC)
    with os.fdopen(fd,"rb") as stream:
        st=os.fstat(stream.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=owner or st.st_nlink!=1 or st.st_mode&0o077:
            raise PermissionError("Invalid telemetry file")
        data=stream.read(maximum+1)
    if len(data)>maximum:raise ValueError("Telemetry too large")
    return json.loads(data,object_pairs_hook=unique_object,parse_constant=lambda _:(_ for _ in ()).throw(ValueError()))


class Publisher:
    def __init__(self,directory,worker):
        self.path=Path(directory)/FILE
        self.worker=worker
        raw=os.getenv("INVOCATION_ID","")
        self.invocation=raw if HEX32.fullmatch(raw) else None
        self.data=dict(schema_version=1,worker_id=worker,invocation_id=self.invocation,
                       published_at=time.time(),mode=None,configuration_version=None,quotes=[],last_quotes=[],health=[],events=[],permissions="unknown",balance=None,balance_history=[],stored_balances={},balance_sampled_at={},opportunities=[])
        try:
            old=safe_read(self.path,os.geteuid())
            if old["worker_id"]==worker:
                self.data["events"]=[event(x) for x in old["events"][-MAX_EVENTS:]]
                self.data["last_quotes"]=[quote(x) for x in old.get("last_quotes",old.get("quotes",[]))[-8:]]
                from finance_schema import balance_frame,MAX_BALANCE_HISTORY
                self.data["balance_history"]=[balance_frame(x) for x in old.get("balance_history",[])[-MAX_BALANCE_HISTORY*2:]]
                # Carry only validated display snapshots across restarts. The
                # current/fresh lease is never restored from these.
                from telemetry_schema import finite
                for mode in ("Normal","Dry-Run"):
                    row=old.get("stored_balances",{}).get(mode)
                    stamp=old.get("balance_sampled_at",{}).get(mode)
                    if row is not None and balance_frame(row)["mode"]==mode and finite(stamp) and stamp<=time.time():
                        self.data["stored_balances"][mode]=balance_frame(row)
                        self.data["balance_sampled_at"][mode]=stamp
        except Exception:pass
        self.pending_balances={}
        self.q=queue.Queue(128)
        self.thread=threading.Thread(target=self._run,daemon=True)
        self.thread.start()
        self.send("event",dict(id=uuid4().hex,at=time.time(),code="starting",block=None))

    def send(self,kind,value):
        try:self.q.put_nowait((kind,value))
        except queue.Full:pass

    def _apply(self,kind,value):
        if kind=="event":
            row=event(value)
            last=self.data["events"][-1] if self.data["events"] else None
            if last and {k:v for k,v in row.items() if k not in ("id","at")}=={k:v for k,v in last.items() if k not in ("id","at")} and row["at"]-last["at"]<1:return
            self.data["events"]=(self.data["events"]+[row])[-MAX_EVENTS:]
        elif kind=="health":
            row=health(value)
            self.data["health"]=[h for h in self.data["health"] if h["venue"]!=row["venue"]]+[row]
            if row["status"]=="failed":
                self.data["opportunities"]=[]
                venue="DEX" if row["venue"]=="RPC" else row["venue"]
                self.data["quotes"]=[q for q in self.data["quotes"] if q["venue"]!=venue]
        elif kind=="quote":
            row=quote(value)
            key=lambda q:(q["venue"],q["base"],q["quote"],q["amount"] if q["venue"]=="KuCoin" else "",
                          q["buy_price"] is not None,q["sell_price"] is not None)
            for field in ("quotes","last_quotes"):
                self.data[field]=([q for q in self.data[field] if key(q)!=key(row)]+[row])[-8:]
        elif kind=="invalidate_quotes":
            if value in ("DEX","KuCoin"):self.data["quotes"]=[q for q in self.data["quotes"] if q["venue"]!=value]
        elif kind=="config":
            mode,version=value
            if mode not in ("Normal","Dry-Run","Read-only") or not HEX64.fullmatch(version):return
            self.data.update(mode=mode,configuration_version=version,quotes=[],balance=None,opportunities=[])
        elif kind=="balance":
            from finance_schema import balance_frame,MAX_BALANCE_HISTORY
            row=balance_frame(value)
            mode=row["mode"]
            # A separate slow display snapshot; retain the newest candidate
            # until its 30-minute sample slot opens, without new network I/O.
            old_candidate=self.pending_balances.get(mode)
            if old_candidate is None or row["at"]>=old_candidate["at"]:
                self.pending_balances[mode]=row
            self._sample_balances(time.time())
            if row["mode"]==self.data["mode"]:
                self.data["balance"]=row
            old=self.data["balance_history"]
            same=[x for x in old if x["mode"]==row["mode"]]
            # Keep recent samples and changes; unchanged rapid refreshes need not consume retention.
            if not same or same[-1]["rows"]!=row["rows"] or row["at"]-same[-1]["at"]>=30:
                same=(same+[row])[-MAX_BALANCE_HISTORY:]
                other=[x for x in old if x["mode"]!=row["mode"]][-MAX_BALANCE_HISTORY:]
                self.data["balance_history"]=sorted(same+other,key=lambda x:x["at"])
        elif kind=="balance_clear":
            self.data["balance"]=None
        elif kind=="opportunity":
            from finance_schema import opportunity
            row=opportunity(value)
            self.data["opportunities"]=[x for x in self.data["opportunities"] if (x["route"],x["side"])!=(row["route"],row["side"])]+[row]
        elif kind=="opportunity_update":
            from finance_schema import opportunity
            route,side,decision,funding=value
            self.data["opportunities"]=[opportunity(x|{"decision":decision,"funding":funding or x["funding"]}) if (x["route"],x["side"])==(route,side) else x for x in self.data["opportunities"]]
        elif kind=="opportunities_clear":
            self.data["opportunities"]=[x for x in self.data["opportunities"] if value is not None and x["route"]!=value]
        elif kind=="permissions":
            if value in ("verified","failed"):self.data["permissions"]=value
        elif kind=="clear":
            self.data["quotes"]=[]
            self.data["opportunities"]=[]
            self.data["balance"]=None

    def _sample_balances(self,now):
        changed=False
        for mode,row in list(self.pending_balances.items()):
            previous=self.data["stored_balances"].get(mode)
            if not row["at"]<=now<row["expires_at"] or previous and row["at"]<=previous["at"]:
                self.pending_balances.pop(mode,None)
                continue
            stamp=self.data["balance_sampled_at"].get(mode)
            if stamp is None or now-stamp>=BALANCE_DISPLAY_INTERVAL:
                self.data["stored_balances"][mode]=row
                self.data["balance_sampled_at"][mode]=now
                self.pending_balances.pop(mode,None)
                changed=True
        return changed

    def _run(self):
        while True:
            try:item=self.q.get(timeout=1 if self.pending_balances else None)
            except queue.Empty:
                try:
                    if self._sample_balances(time.time()):
                        self.data["published_at"]=time.time()
                        atomic(self.path,self.data)
                except Exception:pass
                continue
            stopping=False
            batch=[item]
            while len(batch)<64:
                try:batch.append(self.q.get_nowait())
                except queue.Empty:break
            for kind,value in batch:
                try:
                    if kind=="close":stopping=True;self.data.update(quotes=[],opportunities=[],balance=None)
                    else:self._apply(kind,value)
                except Exception:pass
            try:
                if not stopping:self._sample_balances(time.time())
                self.data["published_at"]=time.time()
                atomic(self.path,self.data)
            except Exception:
                # A telemetry failure must not stop trading or leak raw exceptions.
                pass
            for _ in batch:self.q.task_done()
            if stopping:return

    def close(self):
        self.send("event",dict(id=uuid4().hex,at=time.time(),code="stopped",block=None))
        self.send("close",None)
        self.thread.join(timeout=1)


def start(directory,worker):
    global _sink
    try:_sink=Publisher(directory,worker)
    except Exception:_sink=None


def stop():
    global _sink
    sink,_sink=_sink,None
    if sink:
        try:sink.close()
        except Exception:pass


def send(kind,value):
    if _sink:
        try:_sink.send(kind,value)
        except Exception:pass


def log(code,block=None,**details):
    if _sink:
        send("event",dict(id=uuid4().hex,at=time.time(),code=code,block=block,**details))


def note(venue,ok,duration=None,*,chain=None,block=None,source="engine_read",reason=None):
    if not _sink:return
    try:
        send("health",observation(venue,"success" if ok else "failed",time.time(),
             latency_ms=duration,chain_id=chain,block=block,reason=reason or ("read_ok" if ok else "read_failed"),source=source))
        log(("rpc" if venue=="RPC" else "cex")+("_ok" if ok else "_failed"),block)
    except Exception:pass


def net_config(settings):
    if not _sink:return
    try:
        from configuration_schema import net_values
        import hashlib
        version=hashlib.sha256(json.dumps(dict(scope="metis_netswap",schema=1,values=net_values(settings)),
                       sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
        send("config",(settings.mode,version))
        log("config")
    except Exception:pass


def wall_times(received,expires):
    stamp=time.time()-time.monotonic()
    return received+stamp,expires+stamp


def atomic_text(value,decimals):
    with localcontext() as ctx:
        ctx.prec=max(80,decimals+40)
        return format(Decimal(value).scaleb(-decimals),"f")


def final_prices(row,basis,*,buy=None,sell=None):
    """Display-only final unit prices from the engine's exact cost policy.
    Keep gross and final separate; never apply fees to the trading quote.
    """
    volume=Decimal(row["amount"])
    def side(value):
        if value is None or value<0:return None,None
        return str(value/volume),str(value)
    bp,bc=side(buy);sp,sc=side(sell)
    return row|{"final":dict(basis=basis,buy_price=bp,sell_price=sp,buy_cost=bc,sell_revenue=sc)}


def net_quote(q,latency):
    if not _sink:return
    try:
        # Fixed token identity, no wallet or raw calldata.
        stable={"0xbb06dca3ae6887fabf931640f67cab3e3a16f4dc":"m.USDT",
                "0xea32a96608495e54156ae48931a7c20f0dcc1a21":"m.USDC"}[q.stable_token]
        observed,expires=wall_times(q.received,q.expires)
        row=dict(venue="DEX",base="METIS",quote=stable,amount=atomic_text(q.amount,18),
                 buy_price=str(q.buy_price),sell_price=str(q.sell_price),buy_cost=atomic_text(q.buy,6),
                 sell_revenue=atomic_text(q.sell,6),reserve_base=atomic_text(q.native_reserve,18),
                 reserve_quote=atomic_text(q.stable_reserve,6),fee_bps=q.fee_rate*10,block=int(q.block,16),
                 block_hash=q.block_hash,observed_at=observed,expires_at=expires,latency_ms=latency,
                 router="reserve_calculation")
        row=final_prices(row,"netswap_owner_cost",buy=Decimal(row["buy_cost"])+q.owner_cost("buy"),
                         sell=Decimal(row["sell_revenue"])-q.owner_cost("sell"))
        send("quote",quote(row));log("quote",row["block"])
    except Exception:pass


def cex_quote(side,net,priced,book):
    if not _sink:return
    try:
        if side not in ("buy","sell"):return
        observed,expires=wall_times(book.received,min(book.expires,priced.expires))
        row=dict(venue="KuCoin",base="METIS",quote="USDT",amount=str(net),
                 buy_price=str(priced.gross/net) if side=="buy" else None,
                 sell_price=str(priced.gross/net) if side=="sell" else None,
                 buy_cost=str(priced.gross) if side=="buy" else None,sell_revenue=str(priced.gross) if side=="sell" else None,
                 reserve_base=None,reserve_quote=None,fee_bps=None,block=None,block_hash=None,
                 observed_at=observed,expires_at=expires,latency_ms=None,router="not_applicable")
        net_total=getattr(priced,"net_total",None)
        if isinstance(net_total,Decimal):
            row=final_prices(row,"kucoin_fee",buy=net_total if side=="buy" else None,
                             sell=net_total if side=="sell" else None)
        send("quote",quote(row))
    except Exception:pass


def engine_event(kind,key):
    if not _sink or kind not in ("ok","error"):return
    try:
        # Never pass freeform logger/Telegram text through.
        prefix=key.split(" ",1)[0] if isinstance(key,str) else ""
        name={"Liquidity":"liquidity","Balance":"balance","Pricing":"price","Depth":"price",
              "Configuration":"configuration","Journal":"recovery","Execution":"execution","Preflight":"preflight"}.get(prefix)
        if key=="Quote cycle":name="cycle"
        if key=="Service startup" and kind=="error":log("startup_failed");return
        if key=="Service failure" and kind=="error":log("service_failed");send("clear",None);return
        if name:log(name+("_ok" if kind=="ok" else "_failed"))
    except Exception:pass


def net_rpc_success(q,duration):
    if not _sink:return
    try:note("RPC",True,duration,chain=1088,block=int(q.block,16),source="quote_cycle")
    except Exception:pass
