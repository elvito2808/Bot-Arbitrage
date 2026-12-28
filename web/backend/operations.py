"""Strict validation of F06 broker metadata before HTTP exposure."""
from control_protocol import STATES, RESULTS, UNITS
from notification_schema import policy, revision, history_row, test_request
from system_monitor import SERVICES, RESULTS as UNIT_RESULTS
from telemetry_schema import HEX32,HEX64,finite,integer,event,EVENTS

def shape(d,keys):
    if not isinstance(d,dict) or set(d)!=set(keys.split()):raise ValueError()
def optional(v,validator):
    if v is not None and not validator(v):raise ValueError()
def boolean(v):return type(v) is bool
def bounded(v):return finite(v,maximum=2**53-1)
def validate(message,d):
    if not isinstance(d,dict) or d.get("result") not in RESULTS:raise ValueError()
    action=message["action"]
    if d["result"]!="success":
        shape(d,"result");return d
    if action=="notifications_save":
        shape(d,"result");return d
    if action=="notifications_test":
        shape(d,"result id")
        if not isinstance(d["id"],str) or not HEX32.fullmatch(d["id"]):raise ValueError()
        return d
    if action=="notifications_get":
        shape(d,"result policy revision state applied observed_at server_time queued history last_test can_test cooldown")
        if revision(policy(d["policy"]))!=d["revision"] or d["state"] not in STATES or not finite(d["server_time"]) or not finite(d["cooldown"],120) or not boolean(d["can_test"]):raise ValueError()
        optional(d["applied"],lambda v:isinstance(v,str) and HEX64.fullmatch(v))
        optional(d["observed_at"],finite);optional(d["queued"],lambda v:integer(v,1000))
        if not isinstance(d["history"],list) or len(d["history"])>40:raise ValueError()
        for r in d["history"]:
            history_row(r)
            if r["updated_at"]>d["server_time"]:raise ValueError()
        if d["observed_at"] is None:
            if d["history"] or d["queued"] is not None or d["applied"] is not None or d["can_test"]:raise ValueError()
        elif d["state"]!="active" or not 0<=d["server_time"]-d["observed_at"]<=45:raise ValueError()
        if d["can_test"] and (d["cooldown"]!=0 or d["applied"] is None):raise ValueError()
        if d["last_test"] is not None:test_request(d["last_test"])
        return d
    if action!="system_monitor":raise ValueError()
    shape(d,"result at host_at host disks services databases clock_sync errors log_sources")
    if not finite(d["at"]) or not finite(d["host_at"]) or d["host_at"]>d["at"]:raise ValueError()
    optional(d["clock_sync"],boolean)
    h=d["host"];shape(h,"cpu_percent memory load uptime network")
    optional(h["cpu_percent"],lambda v:finite(v,100));optional(h["uptime"],integer)
    if h["load"] is not None and (not isinstance(h["load"],list) or len(h["load"])!=3 or not all(bounded(x) for x in h["load"])):raise ValueError()
    if h["memory"] is not None:
        m=h["memory"];shape(m,"total available swap_total swap_free")
        if not all(integer(x) for x in m.values()) or m["available"]>m["total"] or m["swap_free"]>m["swap_total"]:raise ValueError()
    if h["network"] is not None:
        n=h["network"];shape(n,"rx_bytes tx_bytes rx_per_second tx_per_second interval")
        if not all(bounded(x) for x in n.values()) or n["interval"]<=0:raise ValueError()
    shape(d["disks"],"root bot_state")
    for x in d["disks"].values():
        if x is not None:
            shape(x,"total free available")
            if not all(integer(y) for y in x.values()) or not x["available"]<=x["free"]<=x["total"]:raise ValueError()
    if set(d["databases"]) not in ({"paper","normal"},{"paper","normal","quickswap"}):raise ValueError()
    for x in d["databases"].values():
        if x is not None:
            shape(x,"bytes modified_at")
            if not integer(x["bytes"]) or not finite(x["modified_at"]):raise ValueError()
    if not isinstance(d["services"],list) or len(d["services"])!=len(SERVICES):raise ValueError()
    seen=set()
    for r in d["services"]:
        shape(r,"id state result pid memory_bytes cpu_ns tasks restarts uptime observed_at")
        if r["id"] not in SERVICES or r["id"] in seen or r["state"] not in STATES or r["result"] not in UNIT_RESULTS:raise ValueError()
        seen.add(r["id"])
        if not finite(r["observed_at"]) or r["observed_at"]>d["at"]:raise ValueError()
        for k in ("pid","memory_bytes","cpu_ns","tasks","restarts","uptime"):optional(r[k],integer)
    if not isinstance(d["log_sources"],list) or len(set(d["log_sources"]))!=len(d["log_sources"]) or not set(d["log_sources"])<=set(UNITS) or not isinstance(d["errors"],list) or len(d["errors"])>20:raise ValueError()
    for e in d["errors"]:
        shape(e,"worker id at code block")
        if e["worker"] not in d["log_sources"]:raise ValueError()
        row=event({k:v for k,v in e.items() if k!="worker"})
        if EVENTS[row["code"]][0] not in ("WARNING","ERROR"):raise ValueError()
    return d
