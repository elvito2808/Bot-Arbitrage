from datetime import date
from control_protocol import STATES as SERVICE_STATES
from telemetry_schema import finite, integer, number
from finance_schema import (MODES, ASSETS, TRADE_PAGE, BALANCE_PAGE, balance_frame, opportunity, MAX_OPPORTUNITIES, MAX_ASSETS,
                            trade, summary, row_shape)

def validate(message,data):
    if not isinstance(data,dict):raise ValueError()
    if data=={"result":"unavailable"}:return data
    if data.get("result")!="success":raise ValueError()
    action=message["action"]
    if action=="finance_live":
        row_shape(data,"result mode state server_time observed opportunities balance")
        if data["mode"] not in (None,*MODES) or data["state"] not in SERVICE_STATES or not finite(data["server_time"]) or type(data["observed"]) is not bool:raise ValueError()
        if not isinstance(data["opportunities"],list) or len(data["opportunities"])>MAX_OPPORTUNITIES:raise ValueError()
        opportunities=[opportunity(o) for o in data["opportunities"]]
        now=data["server_time"]
        for o in opportunities:
            if not o["at"]<=now<o["expires_at"]:raise ValueError()
        frame=balance_frame(data["balance"]) if data["balance"] is not None else None
        if frame and (frame["mode"]!=data["mode"] or not frame["at"]<=now<frame["expires_at"]):raise ValueError()
        if (opportunities or frame) and (not data["observed"] or data["state"]!="active" or data["mode"] not in MODES):raise ValueError()
        return data
    mode=message["mode"]
    if mode not in MODES or data.get("mode")!=mode:raise ValueError()
    if action=="balance_history":
        row_shape(data,"result mode available page more frames stored_inventory")
        if data["page"]!=message["page"] or type(data["more"]) is not bool or type(data["available"]) is not bool or not isinstance(data["frames"],list) or len(data["frames"])>BALANCE_PAGE:raise ValueError()
        for row in data["frames"]:
            if balance_frame(row)["mode"]!=mode:raise ValueError()
        if not data["available"] and data["frames"]:raise ValueError()
        if data["stored_inventory"] is not None:
            if mode!="Dry-Run" or not isinstance(data["stored_inventory"],list) or not 1<=len(data["stored_inventory"])<=MAX_ASSETS:raise ValueError()
            seen=set()
            for row in data["stored_inventory"]:
                row_shape(row,"venue asset available held protected reserve_low")
                k=row["venue"],row["asset"]
                if k[0] not in ASSETS or k[1] not in ASSETS[k[0]] or k in seen or row["held"] is not None or row["protected"] is not None or row["reserve_low"] is not None:raise ValueError()
                seen.add(k);number(row["available"])
        return data
    if action=="latest_balance":
        row_shape(data,"result mode frame sampled_at")
        frame=balance_frame(data["frame"]) if data["frame"] is not None else None
        if frame is None:
            if data["sampled_at"] is not None:raise ValueError()
        elif frame["mode"]!=mode or not finite(data["sampled_at"]) or frame["at"]>data["sampled_at"]:raise ValueError()
        return data
    if action in ("trade_summary","completed_trade_summary"):
        row_shape(data,"result mode day summary")
        if not isinstance(data["day"],str) or date.fromisoformat(data["day"]).isoformat()!=data["day"]:raise ValueError()
        summary(data["summary"])
        if action=="completed_trade_summary" and (data["summary"]["count"]!=data["summary"]["complete"] or data["summary"]["active"]):raise ValueError()
        return data
    if action=="trade_history":
        row_shape(data,"result mode records next")
        if not isinstance(data["records"],list) or len(data["records"])>TRADE_PAGE:raise ValueError()
        if data["next"] is not None and (not integer(data["next"]) or data["next"]<1 or not data["records"] or message["before"] is not None and data["next"]>=message["before"]):raise ValueError()
        for r in data["records"]:
            row=trade(r,mode)
            if message["route"]!="all" and row["route"]!=message["route"] or message["state"]!="all" and row["state"]!=message["state"]:raise ValueError()
        return data
    raise ValueError()
