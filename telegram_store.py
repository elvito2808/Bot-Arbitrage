"""Private notification state. Caller commits each input as a single transaction."""
from datetime import datetime, timezone
from decimal import Decimal, localcontext
import json
import logging
import sqlite3
import time
import uuid
from notification_schema import load_policy, allowed, DEFAULT, history_row

ASSETS = ("KUCOIN/METIS", "KUCOIN/USDT", "NETSWAP/METIS", "NETSWAP/M.USDT", "NETSWAP/M.USDC")
FIELDS = ("metis_kucoin", "usdt_kucoin", "metis_netswap", "m.USDT_netswap", "m.USDC_netswap")


def timestamp(at):
    return datetime.fromtimestamp(at, timezone.utc).isoformat(timespec="seconds")


def amounts(data):
    values = tuple(Decimal(data[k]) for k in ASSETS)
    if any(not x.is_finite() or x < 0 for x in values):
        raise ValueError
    return values


def report(event, after):
    fields = dict(mode=event["mode"], status=event["status"],
                  arbitrage="METIS/m.USDT" if event["pair"] == "METIS" else event["pair"])
    fields.update(dict.fromkeys((*FIELDS, "metis_price", "total_usdt", "total_metis",
                                "diff_metis", "diff_usdt", "profit"), "Pending"))
    with localcontext() as ctx:
        ctx.prec = 100
        try:
            end = amounts(after)
            fields.update(zip(FIELDS, end))
            fields.update(total_usdt=end[1]+end[3]+end[4], total_metis=end[0]+end[2])
            start = amounts(event["before"])
            price = Decimal(event["price"])
            if not price.is_finite() or price <= 0 or event["status"] == "UNKNOWN":
                raise ValueError
            if event["mode"] == "Normal":
                expected = list(start)
                if not event["changes"]:
                    raise ValueError
                for asset, delta in event["changes"]:
                    expected[ASSETS.index(asset)] += Decimal(delta)
                if tuple(expected) != end:
                    raise ValueError
            dm = fields["total_metis"] - (start[0]+start[2])
            du = fields["total_usdt"] - (start[1]+start[3]+start[4])
            fields.update(metis_price=price, diff_metis=dm, diff_usdt=du, profit=du+dm*price)
        except (ArithmeticError, KeyError, TypeError, ValueError):
            pass
    return "\n".join(f"{k}={v}" for k, v in fields.items()), str(fields["profit"])


class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS state(k TEXT PRIMARY KEY, v TEXT);
            CREATE TABLE IF NOT EXISTS queue(id TEXT PRIMARY KEY, rank INTEGER, body TEXT,
                                             due REAL DEFAULT 0, tries INTEGER DEFAULT 0);
            CREATE TABLE IF NOT EXISTS history(category TEXT, line TEXT);
            CREATE TABLE IF NOT EXISTS dashboard_delivery(
                queue_id TEXT PRIMARY KEY, public_id TEXT NOT NULL, event TEXT NOT NULL,
                level TEXT NOT NULL, mode TEXT, at REAL NOT NULL, updated REAL NOT NULL,
                delivery TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, expires REAL
            );
        """)

    def get(self, key, default=None):
        row = self.db.execute("SELECT v FROM state WHERE k=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def put(self, key, value):
        self.db.execute("INSERT OR REPLACE INTO state VALUES (?,?)", (key, json.dumps(value)))

    def enqueue(self, rank, body, at=None, identity=None):
        identity = identity or uuid.uuid4().hex
        body = f"{timestamp(time.time() if at is None else at)} #{identity}\n{body}"
        self.db.execute("INSERT OR IGNORE INTO queue(id,rank,body) VALUES(?,?,?)",
                        (identity, rank, body[:4000]))
        if self.db.execute("SELECT count(*) FROM queue").fetchone()[0] > 1000:
            dropped, = self.db.execute("SELECT id FROM queue ORDER BY rank DESC,rowid LIMIT 1").fetchone()
            self.db.execute("DELETE FROM queue WHERE id=?", (dropped,))
            self.delivery(dropped,"dropped")
            logging.warning("Notification dropped id=%s", dropped)

    def delivery(self, identity, state, *, attempt=False):
        self.db.execute("UPDATE dashboard_delivery SET delivery=?,updated=?,attempts=attempts+? WHERE queue_id=?",
                        (state,time.time(),int(attempt),identity))

    def track(self, identity, event, level, mode, at, state, *, public_id=None, expires=None):
        self.db.execute("INSERT OR IGNORE INTO dashboard_delivery VALUES(?,?,?,?,?,?,?,?,0,?)",
                        (identity,public_id or uuid.uuid4().hex,event,level,mode,at,time.time(),state,expires))
        self.db.execute("""DELETE FROM dashboard_delivery WHERE queue_id NOT IN
            (SELECT queue_id FROM dashboard_delivery ORDER BY rowid DESC LIMIT 100)
            AND queue_id NOT IN (SELECT id FROM queue)""")

    def alert(self, event, level, mode, rank, body, at=None, identity=None):
        at=time.time() if at is None else at
        identity=identity or uuid.uuid4().hex
        try:enabled=allowed(load_policy(),event,level)
        except Exception:enabled=allowed(DEFAULT,event,level) # preserve existing alerts if preferences unreadable
        self.track(identity,event,level,mode if mode in ("Normal","Dry-Run") else None,at,"queued" if enabled else "suppressed")
        if enabled:self.enqueue(rank,body,at,identity)

    def test_alert(self, request, now):
        identity="dashboard-test-"+request["id"]
        # Record watermark before any delivery. Old mailbox contents never replay.
        if self.get("dashboard_test")==request["id"]:return
        self.put("dashboard_test",request["id"])
        current= request["at"]<=now<request["expires_at"]
        self.track(identity,"test","INFO",None,request["at"],"queued" if current else "expired",
                   public_id=request["id"],expires=request["expires_at"])
        if current:self.enqueue(2,"Bot-Arbitrage dashboard notification test",now,identity)

    def expire_tests(self,now):
        rows=self.db.execute("SELECT queue_id FROM dashboard_delivery WHERE event='test' AND expires<=? AND delivery='queued'",(now,)).fetchall()
        for (identity,) in rows:
            self.db.execute("DELETE FROM queue WHERE id=?",(identity,))
            self.delivery(identity,"expired")

    def dashboard_history(self):
        rows=self.db.execute("SELECT public_id,event,level,mode,at,updated,delivery,attempts FROM dashboard_delivery ORDER BY rowid DESC LIMIT 40").fetchall()
        return [history_row(dict(zip(("id","event","level","mode","at","updated_at","delivery","attempts"),r))) for r in rows]

    def log(self, category, line):
        self.db.execute("INSERT INTO history VALUES(?,?)", (category, line))
        self.db.execute("""DELETE FROM history WHERE category=? AND rowid NOT IN
                        (SELECT rowid FROM history WHERE category=? ORDER BY rowid DESC LIMIT 100)""",
                        (category, category))

    def trade(self, e, after=None):
        mode = e["mode"]
        body, profit = report(e, after or e.get("after", {}))
        key = e["identity"] + "-" + e["status"]
        if profit != "Pending":
            key += "-resolved"
        if self.get(mode+"last_id") == key:
            return
        self.put(mode+"last_id", key)
        self.put(mode+"last_trade", body)
        self.put(mode+"profit", "Last trade USDT " + profit)
        self.log("trade_logs", f'{timestamp(e["at"])} {mode} {e["pair"]} {e["status"]} profit={profit}')
        self.alert("trade","INFO",mode,0,body,e["at"],key)
        if mode == "Normal":
            self.put("pending", e if profit == "Pending" and e.get("changes") else None)

    def shared_trade(self,e):
        """Use journal/ledger-derived PnL; never infer ORBS or POL prices from balances."""
        import re
        from finance_schema import market, signed, STATES
        if not isinstance(e["identity"],str) or not re.fullmatch(r"[a-f0-9]{32}",e["identity"]) or e["status"] not in STATES:
            raise ValueError("Invalid shared trade")
        market(e["pair"])
        pnl="Unknown" if e["pnl"] is None else signed(e["pnl"])
        if e["mode"]=="Normal" and e["status"]!="COMPLETE" and pnl!="Unknown":
            raise ValueError("Unverified realized PnL")
        key=e["identity"]+"-"+e["status"]
        if self.get(e["mode"]+"last_id")==key:return
        body=f'{e["mode"]} {e["pair"]} {e["status"]} — {"hypothetical" if e["mode"]=="Dry-Run" else "recorded realized"} PnL USDT: {pnl}'
        self.put(e["mode"]+"last_id",key)
        self.put(e["mode"]+"last_trade",body)
        self.put(e["mode"]+"profit","Last trade USDT "+pnl)
        self.log("trade_logs",body)
        self.alert("trade","INFO" if e["status"]=="COMPLETE" else "WARNING",e["mode"],0,body,e["at"],key)

    def ingest(self, e):
        kind, mode, at = e["kind"], e["mode"], e["at"]
        if mode != self.get("mode"):
            self.put("mode", mode)
        prefix = timestamp(at) + " " + mode + " "
        if kind == "health":
            if e["venue"] in ("Metis", "KuCoin","QuickSwap") and e["result"] in ("Read succeeded", "Read failed", "Disconnected"):
                key = mode + " health " + e["venue"]
                if self.get(key, {}).get("at", 0) <= at:
                    self.put(key, dict(at=at, result=e["result"], invocation=e["invocation"]))
        elif kind == "balance":
            values = e["values"]
            shared_assets=("KUCOIN/ORBS","QUICKSWAP/ORBS","QUICKSWAP/USDC.E","QUICKSWAP/POL")
            self.put(mode+"balance", timestamp(at) + "\n" + "\n".join(
                [f"{name}={values.get(asset, 'Unknown')}" for name, asset in zip(FIELDS, ASSETS)]+
                [f"{asset}={values[asset]}" for asset in shared_assets if asset in values]))
            if mode == "Normal":
                pending = self.get("pending")
                if pending and at >= pending["at"]:
                    self.trade(pending, values)
                    # A complete conflicting observation cannot be repaired by an
                    # unrelated later deposit. Incomplete frames may be retried.
                    if all(k in values for k in ASSETS):
                        self.put("pending", None)
                self.put("frame", [at, values])
        elif kind == "anchor":
            # Never take an inactive asset from a later (possibly post-trade) frame.
            self.put("pending", None)
            stamp, frame = self.get("frame", [0, {}])
            other = "NETSWAP/M.USDC" if e["pair"] == "METIS" else "NETSWAP/M.USDT"
            anchor = {}
            if 0 <= at-stamp <= 60 and all(k in frame for k in ASSETS):
                anchor = {other: frame[other]}
            self.put("anchor", [e["identity"], anchor])
        elif kind == "shared_trade":
            self.shared_trade(e)
        elif kind == "trade":
            if mode == "Normal" and e.get("before"):
                identity, anchor = self.get("anchor", [None, {}])
                if identity == e["identity"]:
                    e["before"] = anchor | e["before"]
            self.trade(e)
        elif kind in ("error", "ok"):
            key = mode + " " + e["key"]
            counts = self.get("errors", {})
            if kind == "ok" and key not in counts:
                return
            count = counts.get(key, 0)
            if kind == "ok":
                if count >= 21:
                    self.alert("recovery","INFO",mode,3,key+" Recovery",at)
                counts.pop(key, None)
            else:
                counts[key] = count = count+1
                self.log("error_logs", prefix+e["key"]+f" failure {count}")
                if count % 21 == 0:
                    self.alert("error","ERROR" if e.get("critical") else "WARNING",mode,1 if e.get("critical") else 3,f"{key} failures={count}",at)
            self.put("errors", counts)
        elif kind == "config":
            self.put(mode+"config", e["text"])
        elif kind in ("service", "opportunity"):
            if kind == "service" and mode == "Normal":
                self.put("frame", [0, {}])
            self.log("logs", prefix+e["text"])
            self.alert(kind,"INFO",mode,2 if kind == "service" else 4,mode+" "+e["text"],at)
