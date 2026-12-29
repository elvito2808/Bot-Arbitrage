"""Broker-side projection reader. Nothing from raw journal or provider errors is returned."""
from contextlib import nullcontext
from pathlib import Path
import hashlib
import pwd
import time
import subprocess
from control_protocol import UNITS, NETSWAP, QUICKSWAP, STATES
from lifecycle_lock import LOCK_DIR
from telemetry_schema import quote, health, event, observation, finite, integer, HEX32, HEX64, CHAIN_IDS, with_deviation
from telemetry_writer import safe_read, atomic_text, FILE, MAX_EVENTS
from connection_config import slot, backup, SLOTS

OPS=("live_get","live_logs","connection_probe","connection_select")
PAGE=40


def selected(worker):
    try:
        s=slot(worker)
    except Exception:return None,False
    try:backup(worker);available=True
    except Exception:available=False
    return s,available


def selection_revision(worker):
    s,available=selected(worker)
    return hashlib.sha256(f"{worker}:{s}:{available}".encode()).hexdigest()


def read_worker(worker,name):
    from shared_control import selected
    if worker==QUICKSWAP and selected():
        account="metis-bot"
        if name!=FILE:raise ValueError("Shared worker projection required")
        return safe_read(Path("/var/lib")/account/"shared-quickswap"/name,pwd.getpwnam(account).pw_uid)
    account="metis-bot" if worker==NETSWAP else "bot-peer-"+worker
    return safe_read(Path("/var/lib")/account/name,pwd.getpwnam(account).pw_uid)


def read_probe(worker):
    account="bot-rpc-"+worker
    return safe_read(Path("/var/lib")/("bot-probe-"+worker)/"probe.json",pwd.getpwnam(account).pw_uid)


def read_telegram():
    data=safe_read(Path("/run/metis-telegram/dashboard-health.json"),pwd.getpwnam("metis-telegram").pw_uid)
    raw=subprocess.run(["/usr/bin/systemctl","--no-ask-password","--no-pager","show",
        "--property=ActiveState","--property=InvocationID","metis-telegram.service"],
        capture_output=True,text=True,check=True,timeout=4,env={"PATH":"/usr/bin:/bin","LC_ALL":"C"}).stdout
    fields=dict(line.split("=",1) for line in raw.splitlines())
    if fields.get("ActiveState")!="active" or fields.get("InvocationID")!=data["invocation"]:raise ValueError()
    row=health(data["health"])
    if row["venue"]!="Telegram" or row["source"]!="telegram_poll":raise ValueError()
    return row


def validate_probe(data,worker,s):
    if (not isinstance(data,dict) or set(data)!={"id","worker","slot","started_at","completed_at","health"}
        or data["worker"]!=worker or data["slot"]!=s or not HEX32.fullmatch(data["id"])
        or not finite(data["started_at"]) or not finite(data["completed_at"])
        or not 0<=data["completed_at"]-data["started_at"]<=30
        or not isinstance(data["health"],list)):raise ValueError()
    rows=[health(x) for x in data["health"]]
    if [r["venue"] for r in rows]!=(["RPC","KuCoin"] if worker==NETSWAP else ["RPC"]) or any(r["source"]!="provider_probe" or not data["started_at"]<=r["at"]<=data["completed_at"] for r in rows):raise ValueError()
    return data|{"health":rows}


def peer_quote(q,latency):
    if not isinstance(q,dict):raise ValueError()
    for k in ("base_decimals","quote_decimals"):
        if not integer(q[k],36):raise ValueError()
    for k in ("reserve_base_atomic","reserve_quote_atomic"):
        if not isinstance(q[k],str) or not q[k].isascii() or not q[k].isdigit() or len(q[k])>78:raise ValueError()
    return quote({k:q[k] for k in ("base","quote","amount","buy_price","sell_price","buy_cost","sell_revenue","fee_bps","block","block_hash","observed_at","expires_at")}|
        dict(venue="DEX",reserve_base=atomic_text(q["reserve_base_atomic"],q["base_decimals"]),
            reserve_quote=atomic_text(q["reserve_quote_atomic"],q["quote_decimals"]),latency_ms=latency,router="matched"))


def current(row,data,worker,now,expected):
    return (row["state"]=="active" and row["invocation"] is not None
        and data["worker_id"]==worker and data["schema_version"]==1 and data["invocation_id"]==row["invocation"]
        and data["mode"]==row["mode"] and finite(data["published_at"]) and 0<=now-data["published_at"]<=600
        and data["configuration_version"] is not None and data["configuration_version"]==expected and row["configuration_revision"] is not None)


def aged(row,now):
    if not 0<=now-row["at"]<=60:return row|{"status":"stale"}
    return row


class Reader:
    def __init__(self,broker,*,read=read_worker,probe_read=read_probe,telegram_read=read_telegram,identity=None):
        self.broker,self.read,self.probe_read,self.telegram_read=broker,read,probe_read,telegram_read
        if identity is None:
            from settings_store import applied_identity
            identity=applied_identity
        self.identity=identity

    def live(self,w):
        # Read-only observations must not take the exclusive lifecycle fence.
        observe=self.broker.observation_status if callable(getattr(type(self.broker),"observation_status",None)) else self.broker.status
        state=observe(w)
        now=self.broker.clock()
        s,available=selected(w)
        rows=[]; historical=[]; hs=[]; last=None; applied=None; price_state="unknown";permissions="unknown"
        diagnostic="worker_stopped" if state["state"]!="active" else "missing_snapshot"
        try:
            managed=w==NETSWAP or w==QUICKSWAP and state["mode"] in ("Normal","Dry-Run")
            data=self.read(w,FILE if managed else "snapshot.json")
            expected=self.identity(w)
            # Publication may occur during the systemd/status or file read.
            now=self.broker.clock()
            if current(state,data,w,now,expected):
                diagnostic="observed"
                applied=data["configuration_version"]
                if not HEX64.fullmatch(applied):raise ValueError()
                if managed:
                    if not isinstance(data["quotes"],list) or len(data["quotes"])>8 or not isinstance(data["health"],list) or len(data["health"])>3:raise ValueError()
                    candidates=[quote(q) for q in data["quotes"]]
                    history=data.get("last_quotes",candidates)
                    if not isinstance(history,list) or len(history)>8:raise ValueError()
                    historical=[quote(q) for q in history]
                    hs=[aged(health(h),now) for h in data["health"]]
                    if data.get("permissions") in ("verified","failed") and state["mode"]=="Normal":permissions=data["permissions"]
                else:
                    status=data["status"]
                    candidates=[peer_quote(data["quote"],data.get("latency_ms"))] if status=="quote" else []
                    historical=[peer_quote(data["last_quote"],None)] if data.get("last_quote") else candidates
                    reason=data["reason"]
                    if status=="quote" or reason in ("disabled","quote_failed","rate_limited"):
                        hs=[aged(observation("RPC","success" if candidates else "disabled" if reason=="disabled" else "failed",
                            data["published_at"],latency_ms=data.get("latency_ms"),
                            chain_id=CHAIN_IDS[w] if candidates else None,block=candidates[0]["block"] if candidates else None,
                            reason="read_ok" if candidates else reason,source="quote_cycle"),now)]
                rows=[q for q in candidates if q["observed_at"]<=now<q["expires_at"]]
                historical=[q for q in historical if q["observed_at"]<=now]
                last=max((q["observed_at"] for q in historical+candidates if q["observed_at"]<=now),default=None)
                price_state="fresh" if rows else "expired" if candidates else "unavailable"
            elif state["state"] in ("inactive","failed") and data["worker_id"]==w and data["schema_version"]==1:
                if managed:
                    history=data.get("last_quotes",data.get("quotes",[]))
                    if not isinstance(history,list) or len(history)>8:raise ValueError()
                    historical=[quote(q) for q in history if q["observed_at"]<=now]
                else:
                    historical=[peer_quote(data["last_quote"],None)] if data.get("last_quote") else []
                last=max((q["observed_at"] for q in historical if q["observed_at"]<=now),default=None)
            elif state["state"]=="active":
                diagnostic=("invocation_mismatch" if data.get("invocation_id")!=state["invocation"] else
                    "configuration_mismatch" if expected is None or data.get("configuration_version")!=expected or data.get("mode")!=state["mode"] else
                    "snapshot_time" if not finite(data.get("published_at")) or not 0<=now-data["published_at"]<=600 else "invalid_snapshot")
        except Exception as error:
            rows=[];historical=[];hs=[];applied=None;last=None;price_state="unknown";permissions="unknown"
            if state["state"]=="active":
                diagnostic="missing_snapshot" if isinstance(error,FileNotFoundError) else "snapshot_access" if isinstance(error,PermissionError) else "invalid_snapshot"
        if w==NETSWAP:
            try:hs.append(aged(self.telegram_read(),now))
            except Exception:pass
        probe=None
        try:
            p=validate_probe(self.probe_read(w),w,s)
            if p["completed_at"]<=now:probe=p|{"health":[aged(h,now) for h in p["health"]]}
        except Exception:pass
        venues=(("RPC","KuCoin","Telegram") if w==NETSWAP else ("RPC","KuCoin") if
                w==QUICKSWAP and state["mode"] in ("Normal","Dry-Run") else ("RPC",))
        for venue in venues:
            if not any(h["venue"]==venue for h in hs):
                hs.append(observation(venue,"unknown",now,reason="unknown"))
        # Detect a lifecycle/config race during file read before yielding any prices.
        check=observe(w)
        if check["revision"]!=state["revision"]:
            rows=[];historical=[];last=None;applied=None;price_state="unknown";permissions="unknown"
            hs=[h|{"status":"unknown","reason":"unknown"} for h in hs]
            diagnostic="state_changed"
        now=self.broker.clock()
        rows=[q for q in rows if q["observed_at"]<=now<q["expires_at"]]
        if not rows and historical:price_state="expired"
        elif price_state=="fresh" and not rows:price_state="expired"
        # Snapshot retained for display only, including quotes invalidated by a later error.
        key=lambda q:(q["venue"],q["base"],q["quote"],q["amount"],q["buy_price"] is not None,q["sell_price"] is not None)
        fresh_keys={key(q) for q in rows}
        historical=[q for q in historical if key(q) not in fresh_keys and q["observed_at"]<=now]
        return dict(result="success",worker=w,server_time=now,state=check["state"],mode=check["mode"],
                    price_state=price_state,diagnostic=diagnostic,quotes=[with_deviation(q) for q in rows],last_quotes=[with_deviation(q) for q in historical],last_at=last,applied=applied,health=hs,permissions=permissions,
                    slot=s,backup_available=available,selection_revision=selection_revision(w),
                    can_select=check["state"] in ("inactive","failed") and check["reboot_intent"] is False and s is not None,
                    revision=check["revision"],probe=probe)

    def logs(self,w,page,limit=PAGE):
        rows=[];available=False
        try:
            data=self.read(w,FILE)
            if data["worker_id"]!=w or data["schema_version"]!=1 or not isinstance(data["events"],list) or len(data["events"])>MAX_EVENTS:raise ValueError()
            rows=sorted((event(e) for e in data["events"]),key=lambda x:(x["at"],x["id"]),reverse=True)
            available=True
        except Exception:pass
        return dict(result="success",worker=w,available=available,page=page,more=len(rows)>(page+1)*limit,events=rows[page*limit:(page+1)*limit])

    def mutate(self,w,m):
        try:
            with (self.broker._lifecycle(w) if callable(getattr(type(self.broker),"_lifecycle",None)) else self.broker.locks(LOCK_DIR/(w+".lock"))):
                if m["action"]=="connection_probe":
                    s=slot(w);now=self.broker.clock()
                    try:old=validate_probe(self.probe_read(w),w,s)
                    except Exception:old=None
                    if old and now-old["completed_at"]<60:return {"result":"denied"}
                    self.broker.system.probe(w)
                    p=validate_probe(self.probe_read(w),w,s)
                    return {"result":"success" if p["started_at"]>=now-1 and p["completed_at"]<=self.broker.clock() and (not old or old["id"]!=p["id"]) else "unverified"}
                state=self.broker._snapshot(w)
                if (state["revision"]!=m["expected"] or selection_revision(w)!=m["selection_revision"]
                    or state["state"] not in ("inactive","failed") or state["reboot_intent"] is not False):return {"result":"denied"}
                s,available=selected(w)
                if s is None or m["slot"]=="backup" and not available:return {"result":"denied"}
                from settings_store import netswap_guard,durable_write
                from connection_config import DIRECTORY
                with netswap_guard(state["mode"]) if w==NETSWAP or w==QUICKSWAP and state["mode"] in ("Normal","Dry-Run") else nullcontext():
                    durable_write(DIRECTORY/f"{w}.rpc-slot.json",{"slot":m["slot"]},mode=0o644)
                return {"result":"success" if slot(w)==m["slot"] else "unverified"}
        except BlockingIOError:return {"result":"busy"}
        except PermissionError:return {"result":"denied"}
        except Exception:return {"result":"unverified"}

    def dispatch(self,m):
        w=m.get("worker");a=m.get("action")
        if w not in UNITS:raise ValueError()
        if a=="live_get" and set(m)=={"action","worker"}:return self.live(w)
        if a=="live_logs" and set(m)=={"action","worker","page"} and integer(m["page"],3):return self.logs(w,m["page"])
        if a=="live_logs" and set(m)=={"action","worker","page","limit"} and m["page"]==0 and m["limit"]==20:return self.logs(w,0,20)
        if a=="connection_probe" and set(m)=={"action","worker"}:return self.mutate(w,m)
        if a=="connection_select" and set(m)=={"action","worker","slot","expected","selection_revision"} and m["slot"] in SLOTS and all(isinstance(m[k],str) and HEX64.fullmatch(m[k]) for k in ("expected","selection_revision")):return self.mutate(w,m)
        raise ValueError()
