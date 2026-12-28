"""QS05 installed composition, protected approval, lifecycle and paper migration.
All providers and accounts are synthetic. No network, unit action or private key.
"""
import json
import os
import sqlite3
from decimal import Decimal as D
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Lock
from time import time, monotonic
from contextlib import nullcontext
from unittest import TestCase
from unittest.mock import Mock, patch

from configuration_schema import GENERAL, GENERAL_DEFAULT, upgrade_public
from control_protocol import NETSWAP, QUICKSWAP
from peer_configuration import default_profile
from shared_control import approval_fingerprint, approved, paper_bound
from shared_service import migrate_paper, load_plan, serve, create_manager, bootstrap_polygon, check_history, drain_once
from shared_qualification import Qualification
from paper_trading import PaperLedger
from dex.netswap.service import config
from dex.quickswap.config import PAIR, ROUTER, CHAIN_ID
from dex.quickswap.client import QuickSwap
from dex.netswap.config import M_USDT
from kucoin.client import KuCoin
from kucoin.price_manager import Cache, Manager
from worker_broker import Broker
from test_worker_broker import FakeSystem
from test_quickswap import Polygon
from test_kucoin_price_manager import Rest
from finance_history import History
from telemetry_writer import Publisher, safe_read
from shared_projection import Projection

WALLET="0x"+"01"*20
INVENTORY={"NetSwap":{"METIS":"100","m.USDT":"100000"},
           "QuickSwap":{"ORBS":"100000","USDC.e":"100000","POL":"1"},
           "KuCoin":{"METIS":"1000","ORBS":"100000","USDT":"100000"}}


class InstalledSharedTests(TestCase):
    def setUp(self):
        temp=TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.bot=self.root/"bot";self.peer=self.root/"peer";self.state=self.root/"state"
        for p in (self.bot,self.peer,self.state):p.mkdir(mode=0o700)
        self.write(self.bot/"service.json",{"mode":"Dry-Run"})
        self.write(self.peer/"general.json",GENERAL_DEFAULT|{"shared_execution":True,"kucoin_validity":19})
        self.write(self.peer/(QUICKSWAP+".json"),default_profile(QUICKSWAP)|{
            "qs_profit_threshold":"0.15","qs_fee_cap":"0.1","qs_paper_pol_rate":"0.5"})
        self.write(self.bot/"shared-balances.json",INVENTORY)
        self.settings=config(self.bot/"service.json")[0]

    def write(self,path,value):
        path.write_text(json.dumps(value));path.chmod(0o600)

    def arm(self):
        (self.bot/"approved-mode").write_text("Dry-Run")
        self.write(self.bot/"shared-approved.json",approval_fingerprint(self.bot,"Dry-Run",self.peer,owner=os.geteuid()))

    def test_selected_plan_and_approval_stale_after_change(self):
        g,q,settings,versions=load_plan(self.bot/"service.json",self.settings,peer_dir=self.peer,config_owner=os.geteuid())
        self.assertEqual((g["kucoin_validity"],D(q["amount"])), (19,D(10000)))
        self.assertEqual(settings.fee_cap,10**17)
        self.assertNotEqual(versions[NETSWAP],versions[QUICKSWAP])
        self.assertFalse(approved(self.bot,"Dry-Run",self.peer,owner=os.geteuid()))
        self.arm()
        self.assertTrue(approved(self.bot,"Dry-Run",self.peer,owner=os.geteuid()))
        self.assertFalse(approved(self.bot,"Normal",self.peer,owner=os.geteuid()))
        self.write(self.peer/"general.json",g|{"kucoin_validity":20})
        self.assertFalse(approved(self.bot,"Dry-Run",self.peer,owner=os.geteuid()))
        self.assertNotEqual(load_plan(self.bot/"service.json",self.settings,peer_dir=self.peer,config_owner=os.geteuid())[3],versions)
        self.assertEqual(upgrade_public(GENERAL,{k:v for k,v in GENERAL_DEFAULT.items()
            if k not in ("shared_execution","kucoin_validity")})["kucoin_validity"],15)

    def test_paper_migration_preserves_current_initial_and_history(self):
        path=self.state/"paper.sqlite3"
        old={"NetSwap":{"METIS":"100","m.USDT":"10"},"KuCoin":{"METIS":"12","USDT":"5"}}
        ledger=PaperLedger(path,old);path.chmod(0o600)
        with sqlite3.connect(path) as db:
            db.execute("UPDATE paper_inventory SET balances=? WHERE id=1",(json.dumps(
                old|{"KuCoin":{"METIS":"9","USDT":"3"}}),))
            db.execute("INSERT INTO paper_trades VALUES ('legacy','2026-01-01','METIS','1','{}')")
        with self.assertRaises(Exception):migrate_paper(path,INVENTORY,lambda:False)
        migrate_paper(path,INVENTORY,lambda:True)
        self.assertEqual(ledger.inventory()["KuCoin"],{"METIS":D(9),"USDT":D(3),"ORBS":D(100000)})
        self.assertTrue(paper_bound(self.state))
        with sqlite3.connect(path) as db:
            raw=json.loads(db.execute("SELECT balances FROM paper_initial_inventory").fetchone()[0])
            self.assertEqual(raw["KuCoin"]["METIS"],"12")
            self.assertEqual(db.execute("SELECT observation FROM paper_trades").fetchone()[0],"legacy")
        migrate_paper(path,INVENTORY|{"QuickSwap":{"ORBS":"0","USDC.e":"0","POL":"0"}},lambda:True)
        self.assertEqual(ledger.inventory()["QuickSwap"]["ORBS"],D(100000))

    def test_group_lifecycle_one_service_and_peer_conflict(self):
        system=FakeSystem();owner=Mock()
        owner.mode.return_value="Dry-Run";owner.intent.return_value=False;owner.approved.return_value="Dry-Run"
        broker=Broker(system=system,netswap=owner,shared=lambda:True,locks=lambda _:nullcontext(),
                     metadata=lambda w:("a"*64,["ORBS/USDC.e"] if w==QUICKSWAP else ["METIS/m.USDT"]),
                     clock=lambda:100,monotonic=lambda:50)
        def act(w,a):return broker.operate(w,a,broker.status(w)["revision"])["result"]
        def command(a,b):
            if a=="start":system.running(NETSWAP);owner.intent.return_value=True
            elif a=="stop":system.rows[NETSWAP].update(ActiveState="inactive",MainPID="0");owner.intent.return_value=False
            return True
        owner.action.side_effect=command
        self.assertEqual(act(QUICKSWAP,"start"),"success")
        self.assertEqual(broker.status(NETSWAP)["invocation"],broker.status(QUICKSWAP)["invocation"])
        self.assertEqual(act(QUICKSWAP,"stop"),"success")
        self.assertEqual(system.calls,[])
        owner.mode.return_value="Normal"
        self.assertEqual(act(QUICKSWAP,"start"),"denied")
        self.assertEqual(act(QUICKSWAP,"enable_boot"),"denied")
        system.rows[QUICKSWAP]["UnitFileState"]="enabled"
        self.assertEqual(broker.status(QUICKSWAP)["reason"],"shared_conflict")
        self.assertNotIn("start",broker.status(NETSWAP)["actions"])

    def test_managed_dry_run_real_composition_and_panel_projection(self):
        # The installed managed branch is exercised using public fixture RPC
        # and depth only. Nothing writes to a blockchain, exchange or systemd.
        self.arm()
        metis=Mock();metis.settings=self.settings;metis.stable_token=M_USDT
        q=Mock(amount=50*10**18,buy=1000*10**6,sell=950*10**6,
               received=monotonic(),expires=monotonic()+10,block_hash="fixture")
        q.owner_cost.return_value=D(3);metis.quote.return_value=q
        metis._prepare_intent.side_effect=lambda side,*a:Mock(limit=1001*10**6 if side=="BUY" else 949*10**6,value=0)
        rpc=Polygon();rpc.head["timestamp"]=hex(int(time()))
        polygon=QuickSwap(rpc)
        def dexes(settings,quick,qs):
            return [("METIS",metis,settings,True),("ORBS/USDC.e",polygon,qs,True)]
        def manager(state,settings,g,versions,dexes,fee):
            result,requests=create_manager(state,settings,g,versions,dexes,fee)
            result.client=KuCoin(result.client.settings,rest=Rest(time))
            self.assertEqual((result.interval,result.validity),(15,19))
            self.assertTrue(result.refresh())
            return result,requests
        net_sink=Publisher(self.state,NETSWAP)
        self.addCleanup(net_sink.close)
        def run(workers,stop,**kw):
            self.assertEqual(len(workers),2)
            self.assertIs(workers[0].ledger,workers[1].ledger)
            self.assertEqual(workers[0].tick(),"filled_dry_run")
            self.assertEqual(workers[1].tick(),"filled_dry_run")
            workers[0].observer.balance(workers)
            workers[0].observer.quick_sink.q.join();net_sink.q.join()
            qs=safe_read(self.state/"shared-quickswap/dashboard-telemetry.json",os.geteuid())
            self.assertEqual({a["venue"] for a in qs["quotes"]},{"DEX","KuCoin"})
            self.assertEqual(qs["mode"],"Dry-Run")
            self.assertEqual([a["base"] for a in qs["quotes"]],["ORBS","ORBS"])
            net=safe_read(self.state/"dashboard-telemetry.json",os.geteuid())
            self.assertTrue(any(a["route"]=="USDC.e" for a in net["opportunities"]))
            self.assertTrue(any(a["asset"]=="ORBS" for a in net["balance"]["rows"]))
            return True
        with patch.dict(os.environ,{"METIS_MANAGED":"1","INVOCATION_ID":"a"*32}),patch(
            "shared_service.verify_peer_stopped"),patch("shared_service.check_history",return_value={}),patch(
            "shared_service.build_dexes",side_effect=dexes),patch("shared_service.create_manager",side_effect=manager),patch(
            "shared_service.run_workers",side_effect=run),patch("telemetry_writer._sink",net_sink),patch("shared_service.running"):
            self.assertTrue(serve(self.bot/"service.json",self.state,self.settings,Event(),lambda:True,peer_dir=self.peer,config_owner=os.geteuid()))
        (self.state/"paper.sqlite3").chmod(0o600)
        history=History(state=self.state,owner=os.geteuid())
        page=history.page("Dry-Run","USDC.e","all",None,None,None)
        self.assertEqual(len(page["records"]),1)
        self.assertEqual(page["records"][0]["amount"],"10000")
        self.assertEqual({a["venue"] for a in page["records"][0]["actions"]},{"QuickSwap","KuCoin"})

    def test_fixed_journal_bootstrap_preserves_existing_history(self):
        from dex.netswap.execution import Journal as MetisJournal
        from dex.netswap.journal import NetSwapJournal
        from kucoin.orders import Orders
        from shared_journal import SharedJournal
        paths={k:str(self.state/(k+".sqlite3")) for k in ("netswap","kucoin")}
        self.write(self.bot/"journals.json",paths)
        for name in paths.values():Path(name).touch(mode=0o600)
        MetisJournal(paths["netswap"]);Orders(paths["kucoin"],Mock(),Mock());NetSwapJournal(paths)
        before={k:Path(v).read_bytes() for k,v in paths.items()}
        with self.assertRaises(Exception):bootstrap_polygon(self.bot,self.state,lambda:False,config_owner=os.geteuid())
        bootstrap_polygon(self.bot,self.state,lambda:True,config_owner=os.geteuid())
        self.assertEqual({k:Path(v).read_bytes() for k,v in paths.items()},before)
        with self.assertRaises(Exception):bootstrap_polygon(self.bot,self.state,lambda:True,config_owner=os.geteuid())
        extended=check_history(self.bot,self.state,lambda:True,require_empty=True,config_owner=os.geteuid())
        self.assertEqual(set(extended),{"netswap","kucoin","quickswap"})
        SharedJournal(extended,"1",lambda:True)
        self.assertEqual(check_history(self.bot,self.state,lambda:True,require_empty=True,config_owner=os.geteuid()),extended)

    def test_safe_stop_disarms_new_admission_until_pending_resolved(self):
        coordinator=Mock();coordinator._gate=Lock();coordinator.journal.open.return_value=[{"id":"pending"}]
        stop,draining=Event(),Event()
        def request(stop,*,blocked):
            if not blocked:stop.set()
            return True
        self.assertTrue(drain_once(coordinator,stop,draining,request))
        self.assertTrue(draining.is_set());self.assertFalse(stop.is_set())
        coordinator.journal.open.return_value=[]
        with coordinator._gate:
            self.assertTrue(drain_once(coordinator,stop,draining,request))
            self.assertFalse(stop.is_set())
        self.assertFalse(drain_once(coordinator,stop,draining,request))
        self.assertTrue(stop.is_set())

    def test_real_entrypoint_selects_managed_composition_only_when_opted_in(self):
        import metis_service
        with patch.dict(os.environ,{"METIS_MANAGED":"1"}),patch("shared_control.selected",return_value=True),patch(
                "shared_service.serve",return_value="fixture") as run:
            self.assertEqual(metis_service.serve(self.bot/"service.json",self.state,Event(),ownership=lambda:True),"fixture")
            self.assertEqual(run.call_args.args[2].mode,"Dry-Run")

    def test_reviewed_evidence_stale_identity_and_rate(self):
        now=time();path=self.bot/"shared-qualification.json"
        data=dict(schema=1,review="a"*40,account="1",wallet=WALLET,chain=CHAIN_ID,base=PAIR.base,
            quote=PAIR.quote,pool=PAIR.pool,router=ROUTER,token_valid_until=now+100,
            fee=dict(rate="0.001",currency="USDT",observed_at=now-1,expires_at=now+60,
                     ceiling_rounding=True,tax_free=True,discount_accounted=True),
            pol=dict(rate="0.5",quality="bounded",source="synthetic",observed_at=now-1,expires_at=now+10))
        self.write(path,data)
        q=Qualification(path,"1",WALLET,owner=os.geteuid())
        self.assertTrue(q.ready())
        self.assertEqual(q.fee("ORBS-USDT","buy").rate,D(".001"))
        self.assertFalse(q.token(None,"0x"+"02"*20))
        self.write(path,data|{"pol":data["pol"]|{"expires_at":now-0.1}})
        self.assertFalse(q.ready())
        with self.assertRaises(ValueError):Qualification(path,"2",WALLET,owner=os.geteuid())
