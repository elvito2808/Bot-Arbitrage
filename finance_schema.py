"""Small public financial projection contract; exact decimals, fixed fields, no account data."""
from decimal import Decimal
import re
from telemetry_schema import finite, integer, number, HEX32, HEX64, BLOCK_HASH

MODES=("Dry-Run","Normal")
ROUTES=("m.USDT","m.USDC","USDC.e")
SIDES=("buy","sell")
ASSETS={"NetSwap":("METIS","m.USDT","m.USDC"),"QuickSwap":("ORBS","USDC.e","POL"),"KuCoin":("METIS","ORBS","USDT","KCS")}
MAX_ASSETS=sum(map(len,ASSETS.values()))
MAX_OPPORTUNITIES=len(ROUTES)*2
DECISIONS=("below_threshold","candidate","funding_unknown","insufficient_funds",
           "preflight_blocked","admitted","filled_dry_run","expired","already_recorded",
           "insufficient_paper_funds","blocked","not_eligible","quote_unavailable","route_filled")
FUNDING=("sufficient","insufficient","unknown")
STATES=("ACTIVE","COMPLETE","FIRST_FAILED","ABORTED","FAILED","INCOMPLETE_FINAL","INCOMPLETE")
TERMINAL=("COMPLETE","FIRST_FAILED","ABORTED","FAILED","INCOMPLETE_FINAL")
FEE_ASSETS=("METIS","m.USDT","m.USDC","USDT","KCS","ORBS","USDC.e","POL")
ORDER_ID=re.compile(r"[A-Za-z0-9_-]{1,80}")
MAX_BALANCE_HISTORY=24
BALANCE_PAGE=4
TRADE_PAGE=6
MAX_SUMMARY_ROWS=50000


def signed(x):
    if not isinstance(x,str):raise ValueError("Invalid decimal")
    number(x[1:] if x.startswith("-") else x)
    return x


def money(x):
    """Serialize exact engine values, not JSON binary floats."""
    if not isinstance(x,(Decimal,str,int)) or isinstance(x,bool):raise ValueError()
    v=Decimal(x)
    if not v.is_finite() or abs(v)>Decimal("1e100"):raise ValueError()
    return signed(str(v))


def optional_money(x,*,negative=False):
    if x is None:return None
    return (signed if negative else number)(x)


def row_shape(row,keys):
    if not isinstance(row,dict) or set(row)!=set(keys.split()):raise ValueError("Invalid projection")


def market(route):
    if route in ("METIS","m.USDT","METIS/m.USDT"):return "m.USDT"
    if route in ("METIS/m.USDC","m.USDC"):return "m.USDC"
    if route in ("ORBS/USDC.e","USDC.e"):return "USDC.e"
    raise ValueError("Invalid route")


def balance_frame(row):
    row_shape(row,"id mode at expires_at rows")
    if not isinstance(row["id"],str) or not HEX32.fullmatch(row["id"]) or row["mode"] not in MODES or not finite(row["at"]) or not finite(row["expires_at"]) or not 0<row["expires_at"]-row["at"]<=86400:raise ValueError()
    if not isinstance(row["rows"],list) or not 1<=len(row["rows"])<=MAX_ASSETS:raise ValueError()
    seen=set()
    for r in row["rows"]:
        row_shape(r,"venue asset available held protected reserve_low")
        v,a=r["venue"],r["asset"]
        if v not in ASSETS or a not in ASSETS[v] or (v,a) in seen:raise ValueError()
        seen.add((v,a));number(r["available"])
        optional_money(r["held"]);optional_money(r["protected"])
        if r["held"] is not None and (v!="KuCoin" or row["mode"]!="Normal"):raise ValueError()
        if r["protected"] is not None and (v,a) not in (("NetSwap","METIS"),("QuickSwap","POL")):raise ValueError()
        expected=None if r["protected"] is None else Decimal(r["available"])<Decimal(r["protected"])
        if r["reserve_low"] is not expected:raise ValueError()
    return row


def opportunity(row):
    row_shape(row,"route side at expires_at amount threshold estimate decision funding dex_price cex_price buy_total sell_total dex_cost cex_cost dex_floor cex_floor gross_spread")
    if row["route"] not in ROUTES or row["side"] not in SIDES or row["decision"] not in DECISIONS or row["funding"] not in FUNDING:raise ValueError()
    if not finite(row["at"]) or not finite(row["expires_at"]) or not 0<row["expires_at"]-row["at"]<=86400:raise ValueError()
    number(row["amount"]);number(row["threshold"])
    if Decimal(row["amount"])<=0:raise ValueError()
    for k in ("estimate","dex_floor","cex_floor","gross_spread"):optional_money(row[k],negative=True)
    for k in ("dex_price","cex_price","buy_total","sell_total","dex_cost","cex_cost"):optional_money(row[k])
    return row


def fee_rows(rows):
    if not isinstance(rows,list) or len(rows)>5:raise ValueError()
    for r in rows:
        row_shape(r,"asset amount")
        if r["asset"] not in FEE_ASSETS:raise ValueError()
        number(r["amount"])
    return rows


def trade(row,mode):
    base="id mode route side state started_at settled_at amount pnl actions balance_reset"
    row_shape(row,base+" estimated_pnl" if isinstance(row,dict) and "estimated_pnl" in row else base)
    if "estimated_pnl" in row:
        if mode!="Normal" or row["route"]!="USDC.e" or row["state"] not in ("COMPLETE","FAILED") or row["pnl"] is not None:raise ValueError()
        signed(row["estimated_pnl"])
    if row["mode"]!=mode or row["route"] not in ROUTES or row["side"] not in SIDES or row["state"] not in STATES:raise ValueError()
    if mode=="Dry-Run" and type(row["balance_reset"]) is not bool or mode=="Normal" and row["balance_reset"] is not None:raise ValueError()
    identity=row["id"]
    if not isinstance(identity,str) or not (HEX32.fullmatch(identity) if mode=="Normal" else identity.startswith("dry-") and HEX64.fullmatch(identity[4:])):raise ValueError()
    for k in ("started_at","settled_at"):
        if row[k] is not None and not finite(row[k]):raise ValueError()
    if row["started_at"] is not None and row["settled_at"] is not None and row["settled_at"]<row["started_at"]:raise ValueError()
    number(row["amount"]);optional_money(row["pnl"],negative=True)
    if Decimal(row["amount"])<=0 or (row["pnl"] is not None and row["state"] not in TERMINAL):raise ValueError()
    if not isinstance(row["actions"],list) or len(row["actions"])>5:raise ValueError()
    dex="QuickSwap" if row["route"]=="USDC.e" else "NetSwap"
    for a in row["actions"]:
        row_shape(a,"venue operation status identity order_id net cash price fee")
        if a["venue"] not in (dex,"KuCoin") or a["operation"] not in ("swap","fok","approve","paper_fill","unknown") or a["status"] not in ("success","failed","partial","unresolved","hypothetical"):raise ValueError()
        for k in ("net","price"):optional_money(a[k])
        optional_money(a["cash"],negative=True);fee_rows(a["fee"])
        if mode=="Dry-Run":
            if a["identity"] is not None or a["order_id"] is not None or a["status"]!="hypothetical":raise ValueError()
        elif a["venue"] in ("NetSwap","QuickSwap"):
            if not isinstance(a["identity"],str) or not BLOCK_HASH.fullmatch(a["identity"]) or a["order_id"] is not None:raise ValueError()
        else:
            if not isinstance(a["identity"],str) or not ORDER_ID.fullmatch(a["identity"]):raise ValueError()
            if a["order_id"] is not None and (not isinstance(a["order_id"],str) or not ORDER_ID.fullmatch(a["order_id"])):raise ValueError()
    return row


def summary(row):
    row_shape(row,"count complete active pnl_known pnl_unknown pnl daily_count daily_pnl_known daily_pnl_unknown daily_pnl undated")
    for k in ("count","complete","active","pnl_known","pnl_unknown","daily_count","daily_pnl_known","daily_pnl_unknown","undated"):
        if not integer(row[k]):raise ValueError()
    for k in ("pnl","daily_pnl"):optional_money(row[k],negative=True)
    if row["pnl_known"]==0 and row["pnl"] is not None or row["daily_pnl_known"]==0 and row["daily_pnl"] is not None:raise ValueError()
    return row
