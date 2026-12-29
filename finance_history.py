"""Read-only, bounded projection of the two installed ledger files.

No user paths, SQL, wallet/account fields, raw intents or recovery operations.
Legacy Normal rows may have no recorded dates. Never infer them from file mtime.
"""
from contextlib import contextmanager, closing
from datetime import datetime, timezone
from decimal import Decimal, localcontext
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import stat
import time

from control_protocol import unique_object, packet
from finance_schema import (MODES, ROUTES, STATES, TERMINAL, TRADE_PAGE, MAX_SUMMARY_ROWS, ASSETS,
                            market, money, trade, summary, fee_rows, FEE_ASSETS, MAX_ASSETS)
from telemetry_schema import finite, integer, BLOCK_HASH, HEX32

STATE=Path("/var/lib/metis-bot")
# Only the managed install's exact files. Custom journal path remains CLI-only.
MANIFEST=Path("/etc/metis-bot/journals.json")
MAX_JSON=262144


def json_value(raw):
    if not isinstance(raw,str) or len(raw)>MAX_JSON:raise ValueError("Invalid history record")
    return json.loads(raw,object_pairs_hook=unique_object,parse_constant=lambda _:(_ for _ in ()).throw(ValueError()))


def checked_file(path,owner):
    st=path.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_uid!=owner or st.st_nlink!=1 or st.st_mode&0o077:
        raise PermissionError("Untrusted history file")
    return st.st_dev,st.st_ino


@contextmanager
def database(path,owner):
    parent=path.parent.lstat()
    if not stat.S_ISDIR(parent.st_mode) or parent.st_uid!=owner or parent.st_mode&0o022:
        raise PermissionError("Untrusted history directory")
    identity=checked_file(path,owner)
    for suffix in ("-journal","-wal","-shm"):
        try:checked_file(Path(str(path)+suffix),owner)
        except FileNotFoundError:pass
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True,timeout=.5)) as db:
        if checked_file(path,owner)!=identity:raise PermissionError("Changed history identity")
        db.row_factory=sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH,MAX_JSON*2)
        deadline=time.monotonic()+1.5
        db.set_progress_handler(lambda: int(time.monotonic()>deadline),1000)
        db.execute("BEGIN")
        yield db


def table(db,name):
    # Physical tables only, not a view or virtual table.
    r=db.execute("SELECT type,sql FROM sqlite_master WHERE name=?",(name,)).fetchone()
    return bool(r and r["type"]=="table" and r["sql"] and r["sql"].upper().lstrip().startswith("CREATE TABLE"))


def utc_day(value):
    return datetime.fromtimestamp(value,timezone.utc).date().isoformat()


def paper_time(value):
    if not isinstance(value,str) or len(value)>40:raise ValueError()
    dt=datetime.fromisoformat(value)
    if dt.tzinfo is None or dt.utcoffset().total_seconds()!=0:raise ValueError()
    v=dt.timestamp()
    if not finite(v):raise ValueError()
    return v


def decimal_text(x):
    return money(x)


def fees(raw):
    if not isinstance(raw,list) or len(raw)>5:raise ValueError()
    out=[]
    for item in raw:
        if not isinstance(item,list) or len(item)!=2 or item[0] not in FEE_ASSETS:raise ValueError()
        out.append(dict(asset=item[0],amount=money(item[1])))
    return fee_rows(out)


def price(gross,net):
    with localcontext() as ctx:
        ctx.prec=80
        if net<=0 or gross<=0:return None
        return money(gross/net)


def paper_row(r):
    d=json_value(r["detail"])
    route=market(r["worker"]);side=d["direction"];amount=money(d["volume"]);ts=paper_time(d["time"])
    if utc_day(ts)!=r["day"]:raise ValueError()
    if not isinstance(d["legs"],list) or len(d["legs"])!=2:raise ValueError()
    legs=[]
    dex="QuickSwap" if route=="USDC.e" else "NetSwap"
    for a in d["legs"]:
        venue=a["venue"];gross=Decimal(money(a["gross"]));leg_side=a["side"]
        expected=side if venue==dex else ("sell" if side=="buy" else "buy")
        if leg_side!=expected or a["stable"]!=(route if venue==dex else "USDT"):raise ValueError()
        legs.append(dict(venue=venue,operation="paper_fill",status="hypothetical",identity=None,order_id=None,
                         net=amount,cash=money(-gross if leg_side=="buy" else gross),price=price(gross,Decimal(amount)),fee=fees(a["costs"])))
    if {a["venue"] for a in legs}!={dex,"KuCoin"}:raise ValueError()
    identity="dry-"+hashlib.sha256(f"{d['time']}\n{r['observation']}".encode()).hexdigest()
    return trade(dict(id=identity,mode="Dry-Run",route=route,side=side,state="COMPLETE",started_at=ts,settled_at=ts,
                      amount=amount,pnl=money(r["pnl"]),actions=legs,balance_reset=d.get("balance_reset") is not None),"Dry-Run")


def normal_row(db,r):
    identity=r["id"]
    if not isinstance(identity,str) or not HEX32.fullmatch(identity):raise ValueError()
    amount=money(json_value(r["policy"])["amount"])
    side=r["side"];route=market(r["worker"]);actions=[]
    raw=db.execute("SELECT seq,venue,identity,operation,actual FROM arb_actions WHERE trade=? ORDER BY seq LIMIT 6",(identity,)).fetchall()
    if len(raw)>5:raise ValueError()
    for a in raw:
        v=a["venue"];operation=a["operation"] if a["operation"] in ("swap","fok","approve") else "unknown"
        item=dict(venue=v,operation=operation,status="unresolved",identity=a["identity"],order_id=None,net=None,cash=None,price=None,fee=[])
        if a["actual"] is not None:
            data=json_value(a["actual"])
            item.update(status=data["status"],net=money(data["net"]),cash=money(data["cash"]),fee=fees(data["fees"]))
            net,cash=Decimal(item["net"]),Decimal(item["cash"])
            # Direct managed swap cash is signed stable principal, pool fee embedded.
            if v in ("NetSwap","QuickSwap") and data.get("cash_valuation") is not None:
                item["cash"]=None
            if v in ("NetSwap","QuickSwap") and data.get("cash_valuation") is None and operation=="swap" and item["status"] in ("success","partial") and (cash<0 if side=="buy" else cash>0):
                item["price"]=price(abs(cash),net)
            if v=="KuCoin":
                # Actual.venue_id is the reconciled order identifier, not a wallet/UID.
                item["order_id"]=data["venue_id"] if item["status"] in ("success","partial") else None
                if operation=="fok" and item["status"] in ("success","partial") and len(item["fee"])==1 and item["fee"][0]["asset"]=="USDT" and data.get("valuation") is None and data.get("cash_valuation") is None and Decimal(money(data["extra_cost"]))==0:
                    with localcontext() as ctx:
                        ctx.prec=80
                        gross=cash+Decimal(item["fee"][0]["amount"])
                        if (cash>0 and gross>0 if side=="buy" else cash<0 and gross<0):
                            item["price"]=price(abs(gross),net)
            # Known failure can also have an exchange order id in the authoritative linked row.
        if v=="KuCoin" and table(db,"kucoin_orders"):
            order=db.execute("SELECT order_id FROM kucoin_orders WHERE client_oid=?",(a["identity"],)).fetchone()
            if order and order["order_id"] is not None:
                if item["order_id"] is not None and item["order_id"]!=order["order_id"]:raise ValueError()
                item["order_id"]=order["order_id"]
        actions.append(item)
    record=dict(id=identity,mode="Normal",route=route,side=side,state=r["state"],started_at=r["started_at"],
                settled_at=r["settled_at"],amount=amount,pnl=None if r["realized"] is None else money(r["realized"]),actions=actions,balance_reset=None)
    if r["disposition"] is not None:
        disposition=json_value(r["disposition"])
        if isinstance(disposition,dict) and disposition.get("pnl_quality")=="owner-estimated":
            record["estimated_pnl"]=money(disposition["estimated_pnl"])
    return trade(record,"Normal")


class History:
    def __init__(self,*,state=STATE,owner=None,manifest=MANIFEST,manifest_owner=0,clock=time.time):
        self.state,self.owner,self.manifest,self.clock=state,owner,manifest,clock
        self.manifest_owner=manifest_owner

    def _open(self,mode):
        if mode not in MODES:raise ValueError()
        owner=self.owner
        if owner is None:
            import pwd
            owner=pwd.getpwnam("metis-bot").pw_uid
        if mode=="Normal":
            from peer_configuration import read_public
            # Verify the configured journal is the installed fixed location.
            paths=read_public(self.manifest,owner=self.manifest_owner)
            if paths!={k:str(self.state/(k+".sqlite3")) for k in ("netswap","kucoin")}:raise ValueError("Nonstandard history location")
        return database(self.state/("paper.sqlite3" if mode=="Dry-Run" else "kucoin.sqlite3"),owner)

    def inventory(self):
        with self._open("Dry-Run") as db:
            if not table(db,"paper_inventory"):raise ValueError()
            row=db.execute("SELECT balances FROM paper_inventory WHERE id=1").fetchone()
            if row is None:raise ValueError()
            data=json_value(row[0]);out=[]
            if set(data) not in ({"NetSwap","KuCoin"},set(ASSETS)):raise ValueError()
            from telemetry_schema import number
            for venue,assets in data.items():
                if not isinstance(assets,dict) or not set(assets)<=set(ASSETS[venue]):raise ValueError()
                for asset,value in assets.items():
                    out.append(dict(venue=venue,asset=asset,available=number(money(value)),held=None,protected=None,reserve_low=None))
            if not 1<=len(out)<=MAX_ASSETS:raise ValueError()
            return out

    @staticmethod
    def _layout(db,mode):
        if mode=="Dry-Run":
            if not table(db,"paper_trades"):raise ValueError()
            return "paper_trades t","","NULL","NULL"
        if not table(db,"arb_trades") or not table(db,"arb_actions"):raise ValueError()
        has_time=table(db,"arb_dashboard_times")
        return ("arb_trades t"," LEFT JOIN arb_dashboard_times dt ON dt.trade=t.id" if has_time else "",
                "dt.started_at" if has_time else "NULL","dt.settled_at" if has_time else "NULL")

    def page(self,mode,route,state,before,since,until):
        with self._open(mode) as db:
            table_name,join,start,settled=self._layout(db,mode)
            conditions=[];params=[]
            if route!="all":
                if route=="m.USDT":conditions.append("t.worker IN (?,?)");params.extend(("METIS","METIS/m.USDT"))
                else:conditions.append("t.worker=?");params.append("ORBS/USDC.e" if route=="USDC.e" else "METIS/m.USDC")
            if before is not None:conditions.append("t.rowid<?");params.append(before)
            if mode=="Dry-Run":
                if state not in ("all","COMPLETE"):conditions.append("0")
                if since:conditions.append("t.day>=?");params.append(since)
                if until:conditions.append("t.day<=?");params.append(until)
                columns="t.rowid AS cursor,t.observation,t.worker,t.day,t.pnl,t.detail"
            else:
                if state!="all":conditions.append("t.state=?");params.append(state)
                if since:conditions.append(f"date({start},'unixepoch')>=?");params.append(since)
                if until:conditions.append(f"date({start},'unixepoch')<=?");params.append(until)
                disposition="t.disposition" if any(r["name"]=="disposition" for r in db.execute("PRAGMA table_info(arb_trades)")) else "NULL"
                columns=f"t.rowid AS cursor,t.id,t.worker,t.side,t.policy,t.state,t.realized,{start} AS started_at,{settled} AS settled_at,{disposition} AS disposition"
            sql=f"SELECT {columns} FROM {table_name}{join}"+(" WHERE "+" AND ".join(conditions) if conditions else "")+" ORDER BY t.rowid DESC LIMIT ?"
            rows=db.execute(sql,(*params,TRADE_PAGE+1)).fetchall()
            records=[paper_row(r) if mode=="Dry-Run" else normal_row(db,r) for r in rows[:TRADE_PAGE]]
            # Keep each response within the unchanged Unix protocol bound.
            while True:
                count=len(records)
                cursor=rows[count-1]["cursor"] if count and len(rows)>count else None
                if cursor is not None and not integer(cursor):raise ValueError()
                response=dict(result="success",mode=mode,records=records,next=cursor)
                try:packet(response);return response
                except ValueError:
                    if count<=1:raise
                    records.pop()

    def totals(self,mode,*,routes=None,completed_only=False):
        if routes is not None and (not routes or not set(routes)<=set(ROUTES)):raise ValueError("Unknown route filter")
        with self._open(mode) as db,localcontext() as ctx:
            ctx.prec=180
            table_name,join,start,settled=self._layout(db,mode)
            if mode=="Dry-Run":
                cols="t.worker,'COMPLETE' AS state,t.pnl AS pnl,t.day AS day"
            else:
                cols=f"t.worker,t.state,t.realized AS pnl,date({settled},'unixepoch') AS day"
            today=utc_day(self.clock())
            stats=dict(count=0,complete=0,active=0,pnl_known=0,pnl_unknown=0,pnl=None,daily_count=0,
                       daily_pnl_known=0,daily_pnl_unknown=0,daily_pnl=None,undated=0)
            total=daily=Decimal(0)
            names={"m.USDT":("METIS","METIS/m.USDT","m.USDT"),"m.USDC":("METIS/m.USDC","m.USDC"),"USDC.e":("ORBS/USDC.e","USDC.e")}
            selected=tuple(n for r in routes for n in names[r]) if routes is not None else ()
            filters=[]
            if selected:filters.append("t.worker IN ("+",".join("?" for _ in selected)+")")
            if completed_only and mode=="Normal":filters.append("t.state='COMPLETE'")
            where=" WHERE "+" AND ".join(filters) if filters else ""
            for r in db.execute(f"SELECT {cols} FROM {table_name}{join}{where} LIMIT ?",(*selected,MAX_SUMMARY_ROWS+1)):
                market(r["worker"]);state=r["state"]
                if state not in STATES:raise ValueError()
                stats["count"]+=1
                if stats["count"]>MAX_SUMMARY_ROWS:raise ValueError("Summary limit")
                stats["complete"]+=int(state=="COMPLETE")
                if state not in TERMINAL:
                    stats["active"]+=1
                    continue
                # ABORTED with null realized is unknown, not invented zero.
                known=r["pnl"] is not None
                value=Decimal(money(r["pnl"])) if known else None
                stats["pnl_known" if known else "pnl_unknown"]+=1
                if known:total+=value
                if r["day"] is None:stats["undated"]+=1
                elif r["day"]==today:
                    stats["daily_count"]+=1
                    stats["daily_pnl_known" if known else "daily_pnl_unknown"]+=1
                    if known:daily+=value
            if stats["pnl_known"]:stats["pnl"]=money(total)
            if stats["daily_pnl_known"]:stats["daily_pnl"]=money(daily)
            return dict(result="success",mode=mode,day=today,summary=summary(stats))
