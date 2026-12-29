"""Offline regression for F05, with real SQLite files and read-only broker projections."""
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock, patch
from decimal import Decimal
from types import SimpleNamespace
from control_protocol import NETSWAP
from finance_history import History
from finance_reader import FinanceReader
from finance_schema import opportunity, balance_frame
import finance_publish

NOW=1800000000
DAY="2027-01-15"
CONFIG="a"*64
INVOCATION="b"*32

def frame(mode="Dry-Run",now=NOW):
    return dict(id="c"*32,mode=mode,at=now-1,expires_at=now+60,rows=[
        dict(venue="NetSwap",asset="METIS",available="12.123456789012345678",held=None,protected="15",reserve_low=True),
        dict(venue="KuCoin",asset="USDT",available="100",held="3" if mode=="Normal" else None,protected=None,reserve_low=None)])

def opp(now=NOW,side="buy"):
    return opportunity(dict(route="m.USDT",side=side,at=now-1,expires_at=now+60,amount="10",threshold="0.5",
        estimate="1.25" if side=="buy" else "-0.25",decision="candidate" if side=="buy" else "below_threshold",
        funding="sufficient",dex_price="1.1",cex_price="1.25",buy_total="11",sell_total="12.5",
        dex_cost="0.1",cex_cost="0.15",dex_floor=None,cex_floor=None,gross_spread="1.5"))

def populate(root,now=NOW):
    from datetime import datetime,timezone
    t=datetime.fromtimestamp(now-20,timezone.utc).isoformat()
    day=t[:10]
    p=root/"paper.sqlite3"
    with sqlite3.connect(p) as db:
        db.executescript("CREATE TABLE paper_trades(observation TEXT PRIMARY KEY,day TEXT,worker TEXT,pnl TEXT,detail TEXT); CREATE TABLE paper_inventory(id INTEGER PRIMARY KEY,balances TEXT)")
        for i in range(8):
            detail=dict(time=t,direction="buy",volume="10",legs=[
                dict(venue="NetSwap",side="buy",gross="11",stable="m.USDT",costs=[["METIS","0.1"]]),
                dict(venue="KuCoin",side="sell",gross="12.5",stable="USDT",costs=[["USDT","0.15"]])])
            db.execute("INSERT INTO paper_trades VALUES(?,?,?,?,?)",(str(i),day,"METIS","1.25",json.dumps(detail)))
        db.execute("INSERT INTO paper_inventory VALUES(1,?)",(json.dumps({"NetSwap":{"METIS":"12.123456789012345678"},"KuCoin":{"USDT":"100"}}),))
    p.chmod(0o600)
    k=root/"kucoin.sqlite3"
    with sqlite3.connect(k) as db:
        db.executescript("CREATE TABLE arb_trades(id TEXT PRIMARY KEY,worker TEXT,side TEXT,policy TEXT,resources TEXT,state TEXT,realized TEXT); CREATE TABLE arb_actions(trade TEXT,seq INTEGER,venue TEXT,identity TEXT,operation TEXT,actual TEXT); CREATE TABLE arb_dashboard_times(trade TEXT PRIMARY KEY,started_at REAL,settled_at REAL);CREATE TABLE kucoin_orders(client_oid TEXT,order_id TEXT)")
        for i,state,pnl in ((1,"COMPLETE","-0.125"),(2,"ACTIVE",None),(3,"ABORTED",None)):
            identity=f"{i:032x}"
            db.execute("INSERT INTO arb_trades VALUES(?,?,?,?,?,?,?)",(identity,"METIS","buy",'{"amount":"10"}','{"password":"DO_NOT_EXPOSE"}',state,pnl))
            if i==1:
                db.execute("INSERT INTO arb_dashboard_times VALUES(?,?,?)",(identity,now-30,now-10))
                db.execute("INSERT INTO arb_actions VALUES(?,?,?,?,?,?)",(identity,1,"NetSwap","0x"+"d"*64,"swap",json.dumps(dict(status="success",net="10",cash="-11",fees=[["METIS","0.1"]],venue_id="unused",secret="DO_NOT_EXPOSE"))))
                db.execute("INSERT INTO arb_actions VALUES(?,?,?,?,?,?)",(identity,2,"KuCoin","client-1","fok",json.dumps(dict(status="success",net="10",cash="12",fees=[["USDT","0.1"]],venue_id="order-1",extra_cost="0"))))
            if i==2:db.execute("INSERT INTO arb_actions VALUES(?,?,?,?,?,NULL)",(identity,1,"NetSwap","0x"+"e"*64,"swap"))
    k.chmod(0o600)
    manifest=root/"journals.json";manifest.write_text(json.dumps({x:str(root/(x+".sqlite3")) for x in ("netswap","kucoin")}));manifest.chmod(0o600)
    return History(state=root,owner=os.geteuid(),manifest=manifest,manifest_owner=os.geteuid(),clock=lambda:now)

def reader(history,now=NOW):
    broker=Mock();broker.clock.return_value=now
    broker.status.return_value=dict(state="active",invocation=INVOCATION,mode="Dry-Run",configuration_revision="f"*64,revision="c"*64)
    data=dict(worker_id=NETSWAP,schema_version=1,invocation_id=INVOCATION,mode="Dry-Run",published_at=now-1,
              configuration_version=CONFIG,opportunities=[opp(now),opp(now,"sell")],balance=frame(now=now),
              balance_history=[frame(now=now),frame("Normal",now=now)])
    return FinanceReader(broker,read=lambda *_:data,identity=lambda _:CONFIG,history=history),broker,data

class FinanceTests(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory();self.addCleanup(d.cleanup);self.root=Path(d.name);self.history=populate(self.root)
    def test_paper_exact_pnl_pagination_and_no_writes(self):
        p=self.root/"paper.sqlite3";before=hashlib.sha256(p.read_bytes()).digest()
        x=self.history.page("Dry-Run","all","all",None,None,None)
        self.assertEqual(len(x["records"]),6);self.assertIsNotNone(x["next"])
        y=self.history.page("Dry-Run","all","all",x["next"],None,None)
        self.assertEqual(len(y["records"]),2);self.assertIsNone(y["next"])
        self.assertEqual(x["records"][0]["actions"][0]["price"],"1.1")
        self.assertEqual(Decimal(self.history.totals("Dry-Run")["summary"]["pnl"]),10)
        self.assertEqual(self.history.inventory()[0]["available"],"12.123456789012345678")
        self.assertEqual(hashlib.sha256(p.read_bytes()).digest(),before)
    def test_normal_legacy_unresolved_and_filter(self):
        x=self.history.page("Normal","all","all",None,None,None)["records"]
        self.assertEqual([r["state"] for r in x],["ABORTED","ACTIVE","COMPLETE"])
        self.assertIsNone(x[0]["started_at"]);self.assertEqual(x[1]["actions"][0]["status"],"unresolved")
        self.assertEqual(x[-1]["actions"][1]["order_id"],"order-1")
        self.assertNotIn("DO_NOT_EXPOSE",str(x))
        self.assertEqual(self.history.totals("Normal")["summary"]["pnl"],"-0.125")
        self.assertEqual(self.history.totals("Normal")["summary"]["undated"],1)
        self.assertEqual(len(self.history.page("Normal","all","all",None,DAY,DAY)["records"]),1)
    def test_owner_estimation_separate_from_realized_totals(self):
        with sqlite3.connect(self.root/"kucoin.sqlite3") as db:
            db.execute("ALTER TABLE arb_trades ADD COLUMN disposition TEXT")
            db.execute("INSERT INTO arb_trades VALUES(?,?,?,?,?,?,?,?)",("f"*32,"ORBS/USDC.e","sell",
                       '{"amount":"10000"}','{}',"COMPLETE",None,
                       '{"pnl_quality":"owner-estimated","estimated_pnl":"0.213529"}'))
        rows=self.history.page("Normal","USDC.e","all",None,None,None)["records"]
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["estimated_pnl"],"0.213529")
        self.assertIsNone(rows[0]["pnl"])
        self.assertEqual(self.history.totals("Normal")["summary"]["pnl"],"-0.125")
        from finance_schema import trade
        with self.assertRaises(ValueError):trade(rows[0]|{"route":"m.USDT"},"Normal")
        with self.assertRaises(ValueError):trade(rows[0]|{"pnl":"0.213529"},"Normal")

    def test_untrusted_files_fail_closed(self):
        p=self.root/"paper.sqlite3";p.chmod(0o644)
        with self.assertRaises(PermissionError):self.history.inventory()
        p.chmod(0o600);p.rename(self.root/"other.db");p.symlink_to(self.root/"other.db")
        with self.assertRaises(PermissionError):self.history.inventory()
    def test_current_expiry_scope_and_revision(self):
        r,b,d=reader(self.history)
        self.assertEqual(len(r.live()["opportunities"]),2);self.assertEqual(r.live()["balance"]["mode"],"Dry-Run")
        self.assertEqual(r.balance_history("Normal",0)["frames"][0]["mode"],"Normal")
        self.assertIsNone(r.balance_history("Normal",0)["stored_inventory"])
        b.clock.return_value=NOW+61
        self.assertEqual(r.live()["opportunities"],[]);self.assertIsNone(r.live()["balance"])
        b.clock.return_value=NOW;d["configuration_version"]="e"*64
        self.assertFalse(r.live()["observed"])
        d["configuration_version"]=CONFIG
        status=b.status.return_value;b.status.side_effect=[status,status|{"revision":"new"}]
        self.assertFalse(r.live()["observed"])
    def test_latest_stored_balance_is_mode_scoped_even_when_stopped(self):
        r,b,d=reader(self.history)
        d["stored_balances"]={m:frame(m) for m in ("Normal","Dry-Run")}
        d["balance_sampled_at"]={m:NOW for m in ("Normal","Dry-Run")}
        b.clock.return_value=NOW+3600
        b.status.side_effect=AssertionError("No service read needed")
        for mode in ("Normal","Dry-Run"):
            sample=r.dispatch(dict(action="latest_balance",mode=mode))
            self.assertEqual(sample["frame"]["mode"],mode)
            self.assertEqual(sample["sampled_at"],NOW)
        d["stored_balances"]["Normal"]=frame("Dry-Run")
        self.assertEqual(r.latest_balance("Normal")["result"],"unavailable")

    def test_display_sampling_separate_and_thirty_minutes(self):
        from telemetry_writer import Publisher, BALANCE_DISPLAY_INTERVAL
        with tempfile.TemporaryDirectory() as d:
            writer=Publisher(Path(d),NETSWAP)
            try:
                writer.q.join()
                with patch("telemetry_writer.time.time",return_value=NOW):
                    writer._apply("balance",frame("Dry-Run"))
                    writer._apply("balance",frame("Normal"))
                newer=frame("Dry-Run",NOW+1799)
                newer["rows"][0]["available"]="13"
                with patch("telemetry_writer.time.time",return_value=NOW+1799):
                    writer._apply("balance",newer)
                self.assertEqual(writer.data["stored_balances"]["Dry-Run"]["rows"][0]["available"],"12.123456789012345678")
                self.assertFalse(writer._sample_balances(NOW+1799.5))
                self.assertTrue(writer._sample_balances(NOW+BALANCE_DISPLAY_INTERVAL))
                self.assertEqual(writer.data["stored_balances"]["Dry-Run"]["rows"][0]["available"],"13")
                self.assertEqual(writer.data["balance_sampled_at"]["Normal"],NOW)
                writer._apply("clear",None)
                self.assertEqual(set(writer.data["stored_balances"]),{"Dry-Run","Normal"})
            finally:writer.close()

    def test_completed_profit_excludes_pending_and_aborted(self):
        with sqlite3.connect(self.root/"kucoin.sqlite3") as db:
            db.execute("UPDATE arb_trades SET realized='-5' WHERE state='ABORTED'")
        summary=self.history.totals("Normal",completed_only=True)["summary"]
        self.assertEqual(summary["complete"],1)
        self.assertEqual(summary["count"],1)
        self.assertEqual(summary["active"],0)
        self.assertEqual(summary["pnl"],"-0.125")

    def test_capture_balances_without_account_or_queries(self):
        from collections import namedtuple
        resource=namedtuple("Resource","venue asset uid")("NETSWAP","METIS","DO_NOT_EXPOSE")
        with patch.object(finance_publish.telemetry,"_sink",True),patch.object(finance_publish.telemetry,"send") as send:
            finance_publish.real_balance({resource:Decimal("0.5")},{"USDT":SimpleNamespace(available=Decimal("3.0001"),held=Decimal("1.2345"))},60,Decimal("1"))
            row=send.call_args.args[1];balance_frame(row)
            self.assertEqual(row["rows"][1]["held"],"1.2345")
            self.assertEqual(row["mode"],"Normal")
            self.assertTrue(row["rows"][0]["reserve_low"])
            self.assertNotIn("DO_NOT_EXPOSE",str(row))
    def test_publisher_scopes_and_history(self):
        from telemetry_writer import Publisher
        with tempfile.TemporaryDirectory() as d:
            writer=Publisher(Path(d),NETSWAP)
            self.addCleanup(writer.close)
            writer.send("config",("Dry-Run",CONFIG));writer.send("balance",frame())
            writer.send("opportunity",opp());writer.send("opportunity_update",("m.USDT","buy","filled_dry_run",None))
            writer.q.join()
            self.assertEqual(writer.data["opportunities"][0]["decision"],"filled_dry_run")
            writer.send("config",("Normal",CONFIG));writer.send("balance",frame("Normal"));writer.q.join()
            self.assertEqual(writer.data["opportunities"],[])
            self.assertEqual({x["mode"] for x in writer.data["balance_history"]},{"Dry-Run","Normal"})
            writer.send("clear",None);writer.q.join()
            self.assertIsNone(writer.data["balance"]);self.assertEqual(len(writer.data["balance_history"]),2)
    def test_actual_journal_records_timestamps_atomically(self):
        from dex.netswap.journal import NetSwapJournal
        from test_trade_execution import Journal, Orders
        from unittest.mock import Mock
        paths={name:self.root/("actual-"+name) for name in NetSwapJournal.LEGACY}
        Journal(paths["netswap"]);Orders(paths["kucoin"],Mock(),Mock())
        journal=NetSwapJournal(paths)
        identity="a"*32
        journal.start(identity,"METIS","buy",{"amount":"10"},[],{}, {})
        journal.finish(identity,"ABORTED")
        with sqlite3.connect(paths["kucoin"]) as db:
            start,end=db.execute("SELECT started_at,settled_at FROM arb_dashboard_times WHERE trade=?",(identity,)).fetchone()
        self.assertGreaterEqual(end,start)
