"""Validate the complete broker projection before exposing it over HTTP."""
from control_protocol import STATES, RESULTS, NETSWAP, QUICKSWAP
from telemetry_schema import health, event, finite, HEX64, HEX32, integer, EVENTS, QUOTE_KEYS, with_deviation, PROJECTION_REASONS

def validate(message,data):
    if not isinstance(data,dict) or data.get("result") not in RESULTS:raise ValueError()
    worker=message["worker"];action=message["action"]
    if action in ("connection_probe","connection_select"):
        if set(data)!={"result"}:raise ValueError()
        return data
    if data["result"]!="success" or data.get("worker")!=worker:raise ValueError()
    if action=="live_logs":
        if set(data)!={"result","worker","available","page","more","events"} or type(data["available"]) is not bool or type(data["more"]) is not bool or data["page"]!=message["page"] or not isinstance(data["events"],list) or len(data["events"])>message.get("limit",40):raise ValueError()
        return data|{"events":[event(e)|{"level":EVENTS[e["code"]][0],"message":EVENTS[e["code"]][1]} for e in data["events"]]}
    if set(data)-{"last_quotes","diagnostic"}!={"result","worker","server_time","state","mode","price_state","quotes","last_at","applied","health","slot","backup_available","selection_revision","can_select","revision","probe","permissions"}:raise ValueError()
    if (data["permissions"] not in ("unknown","verified","failed") or (worker not in (NETSWAP,QUICKSWAP) or data["mode"]!="Normal") and data["permissions"]!="unknown" or not finite(data["server_time"]) or data["state"] not in STATES or data["mode"] not in (None,"Normal","Dry-Run","Read-only")
        or data["price_state"] not in ("unknown","fresh","expired","unavailable") or data["slot"] not in (None,"primary","backup")
        or any(type(data[k]) is not bool for k in ("backup_available","can_select"))
        or any(not isinstance(data[k],str) or not HEX64.fullmatch(data[k]) for k in ("revision","selection_revision"))
        or data["applied"] is not None and (not isinstance(data["applied"],str) or not HEX64.fullmatch(data["applied"]))
        or data["last_at"] is not None and not finite(data["last_at"])
        or not isinstance(data["quotes"],list) or len(data["quotes"])>8 or not isinstance(data["health"],list) or len(data["health"])>3):raise ValueError()
    rows=[]
    for q in data["quotes"]:
        if not QUOTE_KEYS|{"buy_deviation_pct","sell_deviation_pct"}<=set(q)<=QUOTE_KEYS|{"buy_deviation_pct","sell_deviation_pct","final"}:raise ValueError()
        expected=with_deviation({k:v for k,v in q.items() if k not in ("buy_deviation_pct","sell_deviation_pct")})
        if expected!=q:raise ValueError()
        rows.append(expected)
    if rows and (data["state"]!="active" or data["price_state"]!="fresh" or any(not q["observed_at"]<=data["server_time"]<q["expires_at"] for q in rows)):raise ValueError()
    if "diagnostic" in data and data["diagnostic"] not in PROJECTION_REASONS:raise ValueError()
    historical=data.get("last_quotes",[])
    if not isinstance(historical,list) or len(historical)>8:raise ValueError()
    for q in historical:
        if not QUOTE_KEYS|{"buy_deviation_pct","sell_deviation_pct"}<=set(q)<=QUOTE_KEYS|{"buy_deviation_pct","sell_deviation_pct","final"} or with_deviation({k:v for k,v in q.items() if k not in ("buy_deviation_pct","sell_deviation_pct")})!=q or q["observed_at"]>data["server_time"]:raise ValueError()
    hs=[health(h) for h in data["health"]]
    p=data["probe"]
    if p is not None:
        if (not isinstance(p,dict) or set(p)!={"id","worker","slot","started_at","completed_at","health"} or p["worker"]!=worker or p["slot"]!=data["slot"]
            or not isinstance(p["id"],str) or not HEX32.fullmatch(p["id"]) or not finite(p["started_at"]) or not finite(p["completed_at"]) or not isinstance(p["health"],list) or len(p["health"])>2):raise ValueError()
        p=p|{"health":[health(h) for h in p["health"]]}
    return data|{"quotes":rows,"health":hs,"probe":p}
