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
from shared_service import restore_paper_defaults, migrate_paper, load_plan, serve, create_manager, bootstrap_polygon, check_history, drain_once
from shared_qualification import Qualification
from paper_trading import PaperLedger, default_shared_balances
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
        # No installed RPC slot or backup endpoint belongs to this fixture.
        for fixture in (patch("telemetry_reader.slot",return_value="primary"),
                        patch("telemetry_reader.backup",side_effect=FileNotFoundError)):
            fixture.start();self.addCleanup(fixture.stop)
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

    def test_explicit_restore_defaults_keeps_history_and_normal_snapshot(self):
        path=self.state/"paper.sqlite3"
        old={"NetSwap":{"METIS":"0","m.USDT":"0","m.USDC":"0"},
             "KuCoin":{"METIS":"0","USDT":"0","ORBS":"100000"},
             "QuickSwap":{"ORBS":"100000","USDC.e":"5000","POL":"20"}}
        ledger=PaperLedger(path,old);path.chmod(0o600)
        with sqlite3.connect(path) as db:
            db.execute("INSERT INTO paper_trades VALUES ('legacy','2026-01-01','METIS','1','{}')")
        values=default_shared_balances()
        self.write(self.bot/"shared-balances.json",values)
        self.write(self.state/"dashboard-telemetry.json",dict(worker_id=NETSWAP,schema_version=1,
            stored_balances={"Dry-Run":{"sample":"old"},"Normal":{"sample":"real"}},
            balance_sampled_at={"Dry-Run":1,"Normal":2},events=["preserved"]))
        with self.assertRaises(Exception):
            restore_paper_defaults(self.bot,self.state,lambda:False,config_owner=os.geteuid())
        self.assertEqual(ledger.inventory()["NetSwap"]["METIS"],D(0))
        restore_paper_defaults(self.bot,self.state,lambda:True,config_owner=os.geteuid())
        self.assertEqual(ledger.inventory(),{v:{a:D(n) for a,n in b.items()} for v,b in values.items()})
        with sqlite3.connect(path) as db:
            self.assertEqual(json.loads(db.execute("SELECT balances FROM paper_initial_inventory").fetchone()[0]),values)
            self.assertEqual(db.execute("SELECT observation FROM paper_trades").fetchone()[0],"legacy")
            before,restored=db.execute("SELECT before,restored FROM paper_reallocations").fetchone()
            self.assertEqual(json.loads(before)["paper_inventory"],old)
            self.assertEqual(json.loads(restored)["paper_inventory"],values)
            changed=values|{"NetSwap":values["NetSwap"]|{"METIS":"2990"}}
            db.execute("UPDATE paper_inventory SET balances=? WHERE id=1",(json.dumps(changed),))
        # Ordinary restart must NOT restore defaults over existing fills.
        PaperLedger(path,values)
        self.assertEqual(ledger.inventory()["NetSwap"]["METIS"],D(2990))
        display=json.loads((self.state/"dashboard-telemetry.json").read_text())
        self.assertEqual(display["stored_balances"],{"Normal":{"sample":"real"}})
        self.assertEqual(display["balance_sampled_at"],{"Normal":2})
        self.assertEqual(display["events"],["preserved"])
        self.write(self.bot/"service.json",{"mode":"Normal"})
        with self.assertRaises(Exception):
            restore_paper_defaults(self.bot,self.state,lambda:True,config_owner=os.geteuid())
        self.assertEqual(ledger.inventory()["NetSwap"]["METIS"],D(2990))

    def test_restore_defaults_fresh_ledger_and_seed_example(self):
        values=default_shared_balances()
        self.write(self.bot/"shared-balances.json",values)
        restore_paper_defaults(self.bot,self.state,lambda:True,config_owner=os.geteuid())
        self.assertEqual(PaperLedger(self.state/"paper.sqlite3",values).inventory()["KuCoin"]["USDT"],D(15000))
        self.assertEqual(json.loads((Path(__file__).resolve().parents[1]/"examples/paper-balances.json").read_text()),
                         {"NetSwap":values["NetSwap"],"KuCoin":{k:v for k,v in values["KuCoin"].items() if k!="ORBS"}})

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
            self.assertTrue(workers[0].observer.manager.refresh())
            self.assertEqual(workers[0].tick(),"filled_dry_run")
            self.assertEqual(workers[1].tick(),"filled_dry_run")
            projection=workers[0].observer
            projection.cycle("ORBS/USDC.e","OBSERVED",1,50,"pricing")
            projection.failure("ORBS/USDC.e",2,"pricing","invalid_data")
            projection.balance(workers)
            workers[0].observer.quick_sink.q.join();net_sink.q.join()
            qs=safe_read(self.state/"shared-quickswap/dashboard-telemetry.json",os.geteuid())
            self.assertEqual({a["venue"] for a in qs["quotes"]},{"DEX","KuCoin"})
            self.assertEqual(qs["mode"],"Dry-Run")
            self.assertTrue(any(e.get("cycle")==1 and e["code"]=="cycle_ok" for e in qs["events"]))
            self.assertTrue(any(e.get("cycle")==2 and e.get("stage")=="pricing" and e.get("detail")=="invalid_data" for e in qs["events"]))
            self.assertEqual(next(h for h in qs["health"] if h["venue"]=="RPC")["status"],"success")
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
        from shared_qualification import CONTRACTS,POL_SOURCE
        from execution_model import FeeValue
        now=time();mono=monotonic();path=self.bot/"shared-qualification.json"
        hashes={a:"a"*64 for a in CONTRACTS}
        data=dict(schema=2,review="a"*40,account="1",wallet=WALLET,chain=CHAIN_ID,base=PAIR.base,
            quote=PAIR.quote,pool=PAIR.pool,router=ROUTER,token_valid_until=now+100,
            fee=dict(rate="0.001",currency="USDT",observed_at=now-1,expires_at=now+60,
                     ceiling_rounding=True,tax_free=True,discount_accounted=True),
            pol_source=POL_SOURCE,code_hashes=hashes)
        self.write(path,data)
        mark=Mock(return_value=FeeValue("POL",D(".5"),POL_SOURCE,mono-1,mono+10,"bounded",True))
        observed=Mock(return_value=(D(".001"),mono-1,mono+10))
        code=Mock(return_value=hashes)
        args=dict(owner=os.geteuid(),market_mark=mark,actual_rate=observed,code_hashes=code)
        q=Qualification(path,"1",WALLET,**args)
        self.assertTrue(q.ready())
        self.assertEqual(q.fee("ORBS-USDT","buy").rate,D(".001"))
        self.assertFalse(q.token(Mock(block=1),"0x"+"02"*20))
        self.assertTrue(q.token(Mock(block=1),WALLET))
        code.return_value={}
        self.assertFalse(q.token(Mock(block=1),WALLET))
        code.return_value=hashes
        observed.return_value=(D(".002"),mono-1,mono+10)
        self.assertFalse(q.ready())
        observed.return_value=(D(".001"),mono-1,mono+10)
        mark.return_value=FeeValue("POL",D(".5"),POL_SOURCE,mono-10,mono-1,"bounded",True)
        self.assertFalse(q.ready())
        with self.assertRaises(ValueError):Qualification(path,"2",WALLET,**args)
        # Owner identity, rather than a historical external certificate, binds approval.
        identity={"account":"1","metis_wallet":WALLET,"polygon_wallet":WALLET}
        self.write(self.bot/"shared-normal-identity.json",identity)
        (self.bot/"approved-mode").write_text("Normal")
        self.write(self.bot/"shared-approved.json",approval_fingerprint(self.bot,"Normal",self.peer,owner=os.geteuid()))
        self.assertTrue(approved(self.bot,"Normal",self.peer,owner=os.geteuid()))
        self.write(path,data|{"review":"b"*40})
        self.assertTrue(approved(self.bot,"Normal",self.peer,owner=os.geteuid()))
        self.write(self.bot/"shared-normal-identity.json",identity|{"account":"2"})
        self.assertFalse(approved(self.bot,"Normal",self.peer,owner=os.geteuid()))
        self.assertFalse(q.ready())
        # Static expired identity may be parsed for reconciliation, never arming.
        self.write(path,data|{"token_valid_until":now-1})
        self.assertFalse(Qualification(path,"1",WALLET,**args).ready())

    def test_owner_risk_parameters_exact_conversion(self):
        from shared_service import quick_settings
        from peer_configuration import runtime
        self.write(self.peer/(QUICKSWAP+".json"),default_profile(QUICKSWAP)|{
            "qs_profit_threshold":"0.2","qs_fee_cap":"0.5","qs_reserve":"5"})
        g,q,s,_=load_plan(self.bot/"service.json",self.settings,peer_dir=self.peer,config_owner=os.geteuid())
        self.assertEqual((s.fee_cap,s.reserve,D(q["qs_profit_threshold"])),(5*10**17,5*10**18,D(".2")))

    def test_legacy_start_and_release_downgrade_refuse_shared_paper(self):
        import metis_service
        from release_manager import require_history_compatible
        p=self.state/"paper.sqlite3"
        PaperLedger(p,INVENTORY);p.chmod(0o600)
        slot=self.root/"candidate"
        for part in ("bot","web"):(slot/part).mkdir(parents=True)
        with self.assertRaises(PermissionError):require_history_compatible(slot,self.state)
        for part in ("bot","web"):(slot/part/"shared_control.py").write_text("SHARED_HISTORY_VERSION=1")
        require_history_compatible(slot,self.state)
        with patch.dict(os.environ,{"METIS_MANAGED":"1"}),patch("shared_control.selected",return_value=False):
            with self.assertRaises(Exception):metis_service.serve(self.bot/"service.json",self.state,Event())
        self.assertTrue(paper_bound(self.state))

    def test_managed_normal_pending_recovery_without_fresh_qualification(self):
        # Exercise the actual managed branch with synthetic identities, no
        # real credentials/provider or signer; existing journal read is mocked.
        from contextlib import ExitStack
        from kucoin.transport import Credentials
        self.write(self.bot/"service.json",{"mode":"Normal"})
        settings=config(self.bot/"service.json")[0]
        self.write(self.bot/"shared-normal-identity.json",{"account":"1","metis_wallet":WALLET,"polygon_wallet":WALLET})
        (self.bot/"approved-mode").write_text("Normal")
        self.write(self.bot/"shared-approved.json",approval_fingerprint(self.bot,"Normal",self.peer,owner=os.geteuid()))
        creds=self.root/"credentials";creds.mkdir()
        (creds/"account_profile").write_text("{}")
        (creds/"account_polygon-key").write_text("fixture-only")
        journal=Mock(account="1",families=("netswap","quickswap","kucoin"))
        journal.inspect.return_value={k:"complete_resolved" for k in journal.families}
        journal.open.return_value=[{"worker":"ORBS/USDC.e","resources":json.dumps([
            {"venue":"QUICKSWAP","account":WALLET},{"venue":"KUCOIN","account":"1"}])}]
        metis=Mock();polygon=Mock()
        from shared_service import quick_settings
        g,q,qs,_=load_plan(self.bot/"service.json",settings,peer_dir=self.peer,config_owner=os.geteuid())
        def bind(coordinator,*args):
            self.assertEqual(coordinator.admit_new(),not bool(journal.open.return_value))
            self.assertIs(coordinator.journal,journal)
            specs=args[3]
            self.assertEqual(len(specs),2)
            self.assertTrue(specs[1].owner_fixed)
            self.assertTrue(all(spec.request.fee==D(".001") and spec.fees is None for spec in specs))
            self.assertIsNone(specs[1].valuation)
            return ()
        with ExitStack() as stack:
            stack.enter_context(patch.dict(os.environ,{"METIS_MANAGED":"1","CREDENTIALS_DIRECTORY":str(creds)}))
            for name,kwargs in (
                ("shared_service.verify_peer_stopped",{}),("shared_service.check_history",{"return_value":{}}),
                ("shared_service.build_dexes",{"return_value":[("METIS",metis,settings,True),("ORBS/USDC.e",polygon,qs,True)]}),
                ("shared_service.account",{"return_value":(WALLET,"1",Credentials("fixture-key","fixture-secret","fixture-pass"),"fixture")}),
                ("eth_account.Account.from_key",{"return_value":Mock(address=WALLET)}),
                ("shared_service.verify_account",{}),("shared_service.SharedJournal",{"return_value":journal}),
                ("shared_qualification.PublicPOL.refresh",{"side_effect":AssertionError("POL mark not required")}),
                ("shared_qualification.ObservedRate.refresh",{"side_effect":AssertionError("fee proof not required")}),
                ("shared_service.metis_endpoint",{"return_value":"https://metis.example"}),
                ("shared_service.resolve",{"return_value":"https://polygon.example"}),
                ("shared_service._provider",{"return_value":Mock()}),
                ("shared_service.bind_normal",{"side_effect":bind}),
                ("shared_projection.Projection",{}),("shared_service.running",{}),
                ("shared_service.run_workers",{"return_value":"recovery-only"})):
                stack.enter_context(patch(name,**kwargs))
            self.assertEqual(serve(self.bot/"service.json",self.state,settings,Event(),lambda:True,
                                   peer_dir=self.peer,config_owner=os.geteuid()),"recovery-only")
            journal.open.return_value=[]
            self.assertEqual(serve(self.bot/"service.json",self.state,settings,Event(),lambda:True,
                                   peer_dir=self.peer,config_owner=os.geteuid()),"recovery-only")
            # An approval for a different wallet cannot bind the same credentials.
            self.write(self.bot/"shared-normal-identity.json",{"account":"1","metis_wallet":WALLET,"polygon_wallet":"0x"+"02"*20})
            self.write(self.bot/"shared-approved.json",approval_fingerprint(self.bot,"Normal",self.peer,owner=os.geteuid()))
            with self.assertRaises(Exception):
                serve(self.bot/"service.json",self.state,settings,Event(),lambda:True,
                      peer_dir=self.peer,config_owner=os.geteuid())
