"""QS03/QS04 offline integration: one shared account, synthetic venue evidence."""
from decimal import Decimal as D
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier, Thread, Event
from unittest import TestCase
from unittest.mock import Mock, patch
import json
import sqlite3

from web3 import Web3

from balance_manager import Requirement, Resource
from dex.netswap.execution import Journal as MetisJournal, intent_hash
from dex.netswap.client import Intent
from dex.netswap.config import CHAIN_ID, ROUTER
from dex.netswap.journal import NetSwapJournal
from dex.quickswap.adapter import QuickSwapExecution
from dex.quickswap.client import QuickSwap
from dex.quickswap.config import PAIR
from dex.quickswap.execution import Journal as PolygonJournal, Settings
from dex.quickswap.receipt import Settlement
from execution_model import Actual, FeeValue, Plan, Policy, PreparedAction
from kucoin.cached_execution import CachedKuCoinExecution
from kucoin.client import FeePolicy, KuCoin
from kucoin.config import Settings as MarketSettings
from kucoin.execution import AccountFees
from kucoin.orders import Orders
from kucoin.price_manager import Cache, Manager, Request
from kucoin.transport import Credentials, Unavailable
from shared_execution import Route, SharedCoordinator
from shared_journal import SharedJournal
from shared_runtime import NormalSpec, PaperSpec, bind_dry_run, bind_normal, verify_account
from shared_workers import NormalWorker
from test_kucoin_price_manager import Clock, Rest
from test_quickswap import Polygon, BUY, SELL
from test_quickswap_execution import FIXTURE_KEY, WALLET

ZERO = D(0)


class SharedTests(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.paths={n:self.root/n for n in ("netswap","quickswap","kucoin")}
        MetisJournal(self.paths["netswap"])
        PolygonJournal(self.paths["quickswap"],initialize=True)
        Orders(self.paths["kucoin"],Mock(),Mock())
        self.clock=Clock()
        self.mode="Normal"
        self.owner=True
        self.journal=SharedJournal(self.paths,"1",lambda:self.owner,wall=self.clock)
        self.coordinator=SharedCoordinator(self.journal,lambda:self.owner,lambda:self.mode,clock=self.clock)
        self.cache=Cache(self.root/"prices",wall=self.clock,clock=self.clock)
        self.rest=Rest(self.clock)
        self.client=KuCoin(MarketSettings(freshness=15),rest=self.rest,clock=self.clock,wall=self.clock)
        self.requests=[Request("METIS-USDT",D(50),"metis-a",FeePolicy("quote"),FeePolicy("quote")),
                       Request("ORBS-USDT",D(10000),"orbs-a",FeePolicy("quote"),FeePolicy("quote"))]
        self.manager=Manager(self.cache,self.requests,client=self.client)
        self.assertTrue(self.manager.refresh())
        self.rpc=Polygon()
        self.rpc.head["timestamp"]=hex(self.clock())
        self.dex=QuickSwap(self.rpc,clock=self.clock)
        self.settings=Settings(fee_cap=20_000_000,reserve=10**12)
        self.fee=FeeValue("POL",D(".5"),"fixture",self.clock()-1,self.clock()+100,"exact",True,D(".5"))
        self.writer=Mock()
        self.signed=[]
        self.writer.submit.side_effect=self.polygon_send
        self.qs=QuickSwapExecution(self.dex,WALLET,self.settings,self.writer,lambda:FIXTURE_KEY,
             lambda r,q:self.fee,lambda q,w:True,
             lambda:self.coordinator.may_sign("ORBS/USDC.e"),
             lambda:self.coordinator.may_send("ORBS/USDC.e"),clock=self.clock)
        self.qmarket=self.market(1)
        self.metis=self.fixture_metis()
        self.mmarket=self.market(0)
        self.qroute=Route("ORBS/USDC.e",self.qs,self.qmarket,Policy(D(10000),D(".15"),D(".15"),0))
        self.mroute=Route("METIS",self.metis,self.mmarket,Policy(D(50),D(".15"),D(".15"),0))
        self.coordinator.add(self.qroute)
        self.coordinator.add(self.mroute)
        self.result=Mock(return_value=None)
        patcher=patch("dex.quickswap.adapter.finalized",self.result)
        patcher.start()
        self.addCleanup(patcher.stop)

    def market(self,index):
        req=self.requests[index]
        def fee(symbol,side):
            return AccountFees("1",symbol,side,FeePolicy("quote"),req.fee,
                               self.clock()-1,self.clock()+100,True,True,True,True)
        port=Mock()
        m=CachedKuCoinExecution(self.client,port,"1",req,self.cache,fees=fee if index else None)
        m.available=Mock(return_value={m.base:D(100000),m.stable:D(100000),m.kcs:D(100000)})
        def submit(payload):
            worker="ORBS/USDC.e" if index else "METIS"
            self.assertTrue(self.coordinator.may_send(worker))
            self.assertEqual(self.journal.actions(self.journal.trade(worker)["id"])[-1]["identity"],payload["clientOid"])
        port.submit.side_effect=submit
        return m

    def polygon_send(self,raw,*,before_send):
        self.assertTrue(before_send())
        self.assertTrue(self.coordinator.may_send("ORBS/USDC.e"))
        identity=Web3.to_hex(Web3.keccak(raw))
        trade=self.journal.trade("ORBS/USDC.e")
        self.assertEqual(self.journal.actions(trade["id"])[-1]["identity"],identity)
        self.assertEqual(self.journal.inspect()["quickswap"],"complete_resolved")
        self.signed.append(identity)
        return identity

    def fixture_metis(self):
        dex=Mock()
        dex.name="NetSwap"
        base=Resource("NetSwap",WALLET,"METIS-1088","METIS")
        stable=Resource("NetSwap",WALLET,"METIS-1088","m.USDT")
        dex.base,dex.stable=base,stable
        dex.available.return_value={base:D(1000),stable:D(100000)}
        dex.observe.return_value=Mock(buy_price=D(20),sell_price=D(19))
        def plan(side,net,**kw):
            tx=Intent(side.upper(),ROUTER,b"synthetic",0,1000000000,125)
            ident="0x"+"cd"*32
            proof={"wallet":WALLET,"nonce":1,"chain":CHAIN_ID,"signed_hash":ident,
                   "nonce_block":"0x"+"ab"*32,"intent_hash":intent_hash(tx,WALLET,1),
                   "intent":vars(tx)|{"data":tx.data.hex()},"side":side,"base":int(net*10**18)}
            requirements=(Requirement(base,ZERO if side=="buy" else net,D(".01"),D(1)),)
            if side=="buy":
                requirements+=(Requirement(stable,D(1000),ZERO,ZERO),)
            def prepare():
                self.assertTrue(self.coordinator.may_sign("METIS"))
                return PreparedAction(ident,proof,lambda: self.assertTrue(self.coordinator.may_send("METIS")))
            return Plan("swap",net,D(-1001 if side=="buy" else 949),requirements,self.clock()+10,
                        lambda:True,prepare,(base,stable),display_price=D(20 if side=="buy" else 19))
        dex.plan.side_effect=plan
        dex.reconcile.return_value=None
        return dex

    def start_q(self):
        return self.coordinator.start(self.qroute,"buy",self.qs.plan("buy",D(10000)),self.qmarket.plan("sell",D(10000)))

    def success(self):
        self.result.return_value=Settlement(True,PAIR.amount,BUY,9_000_000)

    def market_settlement(self,market,status="success"):
        trade=self.journal.trade("ORBS/USDC.e" if market is self.qmarket else "METIS")
        action=self.journal.actions(trade["id"])[-1]
        proof=json.loads(action["intent"])
        size=D(proof["payload"]["size"])
        price=D(proof["payload"]["price"])
        filled=size if status=="success" else ZERO if status=="failed" else size/2
        funds=filled*price
        fee=(funds*D(".001")).quantize(D(".001"))
        row=proof["payload"]|{"active":False,"id":"actual-order-"+market.symbol,
                              "dealSize":str(filled),"dealFunds":str(funds),"fee":str(fee),"feeCurrency":"USDT"}
        fill={"id":1,"orderId":row["id"],"symbol":market.symbol,"side":proof["payload"]["side"],
              "type":"limit","size":str(filled),"funds":str(funds),"price":str(price),"fee":str(fee),"feeCurrency":"USDT"}
        market.port.lookup.return_value=row
        market.port.fills.return_value=([fill] if filled else [],True)

    def fixed_policy(self):
        # Exercise the actual fixed adapter constructors, with no external
        # fee certificate or POL/USDT mark supplied.
        self.qs=QuickSwapExecution(self.dex,WALLET,self.settings,self.writer,lambda:FIXTURE_KEY,
             None,lambda q,w:True,lambda:self.coordinator.may_sign("ORBS/USDC.e"),
             lambda:self.coordinator.may_send("ORBS/USDC.e"),clock=self.clock,owner_fixed=True)
        old=self.qmarket
        self.qmarket=CachedKuCoinExecution(self.client,old.port,"1",self.requests[1],self.cache,owner_fixed=True)
        self.qmarket.available=old.available
        from dataclasses import replace
        self.qroute=replace(self.qroute,dex=self.qs,market=self.qmarket)
        self.coordinator._routes[self.qroute.name]=self.qroute

    def test_owner_fixed_both_directions_exact_volume_cost_and_frozen_fok(self):
        from owner_pricing import QUICKSWAP_NETWORK_USDT as cost
        from dex.quickswap.paper import paper_leg
        self.fixed_policy()
        for side in ("buy","sell"):
            plan=self.qs.plan(side,D(10000))
            paper=paper_leg(self.dex,self.settings,None,self.dex.quote(),side,clock=self.clock,owner_fixed=True)
            self.assertEqual(paper.observed_cost,cost)
            self.assertEqual(paper.bounded_cost,cost)
            self.assertEqual(plan.cash_floor,(-paper.limit if side=="buy" else paper.limit)-cost)
            self.assertEqual(plan.net,D(10000))
            self.assertEqual(dict(paper.asset_costs)["POL"],D(self.settings.fee_cap)/10**18)
            market=self.qmarket.plan(side,D(10000))
            proof=market.prepare().proof
            self.assertTrue(proof["owner_fixed"])
            self.assertEqual(proof["rate"],"0.001")
            self.assertEqual(proof["fee_currency"],"USDT")
        self.assertEqual(self.start_q(),"PENDING")
        trade=self.journal.trade(self.qroute.name)
        proof=json.loads(self.journal.actions(trade["id"])[0]["intent"])
        self.assertEqual(proof["owner_cost"],str(cost))
        self.assertIsNone(proof["valuation"])
        self.clock.now+=61
        self.rpc.head["timestamp"]=hex(self.clock())
        self.success()
        self.assertEqual(self.coordinator.advance(self.qroute),"PENDING")
        self.market_settlement(self.qmarket)
        self.assertEqual(self.coordinator.advance(self.qroute),"COMPLETE")
        with sqlite3.connect(self.paths["kucoin"]) as db:
            realized,raw=db.execute("SELECT realized,disposition FROM arb_trades WHERE id=?",(trade["id"],)).fetchone()
        disposition=json.loads(raw)
        self.assertIsNone(realized)
        self.assertEqual(disposition["pnl_quality"],"owner-estimated")
        actuals=[Actual.read(a) for a in disposition["observed"]]
        self.assertEqual(actuals[0].fees,(("POL",D(9000000)/10**18),))
        self.assertEqual(D(disposition["estimated_pnl"]),actuals[0].cash+actuals[1].cash-cost)

    def test_owner_fixed_two_reverted_attempts_charge_fixed_cost_twice(self):
        self.fixed_policy()
        self.assertEqual(self.start_q(),"PENDING")
        trade=self.journal.trade(self.qroute.name)
        self.result.return_value=Settlement(False,0,0,9_000_000)
        self.assertEqual(self.coordinator.advance(self.qroute),"RETRY_WAIT")
        self.clock.now+=5
        self.rpc.head["timestamp"]=hex(self.clock())
        self.rpc.reads["eth_getTransactionCount"]="0x2"
        self.rpc.reads["pending"]="0x2"
        self.assertTrue(self.manager.refresh())
        self.assertEqual(self.coordinator.advance(self.qroute),"PENDING")
        self.assertEqual(self.coordinator.advance(self.qroute),"FAILED")
        self.qmarket.port.submit.assert_not_called()
        with sqlite3.connect(self.paths["kucoin"]) as db:
            realized,raw=db.execute("SELECT realized,disposition FROM arb_trades WHERE id=?",(trade["id"],)).fetchone()
        self.assertIsNone(realized)
        self.assertEqual(D(json.loads(raw)["estimated_pnl"]),D("-0.008942"))

    def test_owner_fixed_retry_denied_if_prior_cost_consumes_margin(self):
        from dataclasses import replace
        self.fixed_policy()
        first=self.qs.plan("buy",D(10000))
        second=self.qmarket.plan("sell",D(10000))
        threshold=first.cash_floor+second.cash_floor-D(".002")
        self.assertGreater(threshold,0)
        self.qroute=replace(self.qroute,policy=replace(self.qroute.policy,threshold=threshold))
        self.coordinator._routes[self.qroute.name]=self.qroute
        self.assertEqual(self.coordinator.start(self.qroute,"buy",first,second),"PENDING")
        self.result.return_value=Settlement(False,0,0,9_000_000)
        self.assertEqual(self.coordinator.advance(self.qroute),"RETRY_WAIT")
        self.clock.now+=5
        self.rpc.head["timestamp"]=hex(self.clock())
        self.rpc.reads["eth_getTransactionCount"]="0x2"
        self.rpc.reads["pending"]="0x2"
        self.assertTrue(self.manager.refresh())
        self.assertEqual(self.coordinator.advance(self.qroute),"FAILED")
        self.assertEqual(len(self.signed),1)
        self.qmarket.port.submit.assert_not_called()

    def test_expired_review_after_slow_balance_never_submits_fok(self):
        def short_fee(symbol,side):
            return AccountFees("1",symbol,side,FeePolicy("quote"),D(".001"),
                               self.clock()-1,1800000002,True,True,True,True)
        self.qmarket.fees=short_fee
        self.assertEqual(self.start_q(),"PENDING")
        self.success()
        rows=self.qmarket.available.return_value
        def delayed():
            self.clock.now+=3
            return rows
        self.qmarket.available.side_effect=delayed
        self.assertEqual(self.coordinator.advance(self.qroute),"INCOMPLETE")
        self.qmarket.port.submit.assert_not_called()
        self.assertTrue(self.journal.open())

    def test_revoked_market_fee_during_sign_never_sends_dex(self):
        from dataclasses import replace
        p=self.qs.plan("buy",D(10000))
        def prepare():
            action=p.prepare()
            self.qmarket.fees=lambda *_:None
            return action
        result=self.coordinator.start(self.qroute,"buy",replace(p,prepare=prepare),
                                      self.qmarket.plan("sell",D(10000)))
        self.assertEqual(result,"PAUSED")
        self.writer.submit.assert_not_called()
        self.assertEqual(self.coordinator.advance(self.qroute),"ABORTED")

    def test_revocation_after_intent_denies_transport_and_holds_identity(self):
        self.assertEqual(self.start_q(),"PENDING")
        self.success()
        def submit(payload):
            self.qmarket.fees=lambda *_:None
            self.assertFalse(self.coordinator.may_send(self.qroute.name))
            raise Unavailable("fixture revoked before write")
        self.qmarket.port.submit.side_effect=submit
        self.assertEqual(self.coordinator.advance(self.qroute),"UNKNOWN")
        self.assertEqual(len(self.journal.actions(self.journal.trade(self.qroute.name)["id"])),2)
        self.assertTrue(self.journal.open())

    def test_worker_stop_disarms_new_admission_not_pending_reconciliation(self):
        from dataclasses import replace
        allow=[True]
        self.qroute=replace(self.qroute,admit=lambda:allow[0])
        self.coordinator._routes[self.qroute.name]=self.qroute
        allow[0]=False
        self.assertEqual(self.start_q(),"DISARMED")
        self.assertFalse(self.journal.open())
        self.assertEqual(len(self.signed),0)
        allow[0]=True
        self.assertEqual(self.start_q(),"PENDING")
        allow[0]=False
        self.success()
        self.assertEqual(self.coordinator.advance(self.qroute),"PENDING")
        self.market_settlement(self.qmarket)
        self.assertEqual(self.coordinator.advance(self.qroute),"COMPLETE")
        self.assertFalse(self.journal.open())

    def test_quickswap_complete_then_metis_admitted(self):
        self.assertEqual(self.start_q(),"PENDING")
        self.assertEqual(len(self.signed),1)
        self.assertEqual(self.coordinator.advance(self.qroute),"UNKNOWN")
        self.qmarket.port.submit.assert_not_called()
        self.assertEqual(self.coordinator.start(self.mroute,"buy",self.metis.plan("buy",D(50)),
                                                self.mmarket.plan("sell",D(50))),"BUSY")
        self.success()
        self.assertEqual(self.coordinator.advance(self.qroute),"PENDING")
        self.qmarket.port.submit.assert_called_once()
        self.market_settlement(self.qmarket)
        self.assertEqual(self.coordinator.advance(self.qroute),"COMPLETE")
        self.assertFalse(self.journal.open())
        self.assertEqual(self.coordinator.start(self.mroute,"buy",self.metis.plan("buy",D(50)),
                                                self.mmarket.plan("sell",D(50))),"PENDING")
        self.assertEqual(self.journal.inspect()["netswap"],"complete_resolved")

    def test_durable_hold_on_unknown_restart_and_no_new_order(self):
        self.assertEqual(self.start_q(),"PENDING")
        self.coordinator=SharedCoordinator(SharedJournal(self.paths,"1",lambda:self.owner,wall=self.clock),
                                           lambda:self.owner,lambda:self.mode,clock=self.clock)
        self.coordinator.add(self.qroute);self.coordinator.add(self.mroute)
        self.assertEqual(self.coordinator.advance(self.qroute),"UNKNOWN")
        self.success()
        self.assertEqual(self.coordinator.advance(self.qroute),"INCOMPLETE")
        self.qmarket.port.submit.assert_not_called()
        self.assertEqual(self.coordinator.start(self.mroute,"buy",self.metis.plan("buy",D(50)),
                         self.mmarket.plan("sell",D(50))),"BUSY")

    def test_fok_cannot_precede_dex_and_is_unique(self):
        self.assertEqual(self.start_q(),"PENDING")
        trade=self.journal.trade(self.qroute.name)
        frozen=json.loads(self.journal.shared(trade["id"])["completion"])
        with self.assertRaises(RuntimeError):
            self.journal.intent(trade["id"],1,"KuCoin",frozen["identity"],"fok",frozen["proof"],{})
        self.success()
        self.assertEqual(self.coordinator.advance(self.qroute),"PENDING")
        with self.assertRaises(RuntimeError):
            self.journal.intent(trade["id"],2,"KuCoin",frozen["identity"],"fok",frozen["proof"],{})
        self.assertEqual(self.coordinator.advance(self.qroute),"UNKNOWN")
        self.qmarket.port.submit.assert_called_once()

    def test_expired_price_skip_and_no_worker_network_price_request(self):
        before=list(self.rest.calls)
        worker=NormalWorker(self.qroute,self.coordinator)
        self.clock.now+=16
        self.rpc.head["timestamp"]=hex(self.clock())
        self.assertEqual(worker.tick(),"SKIP")
        self.assertEqual(self.rest.calls,before)
        self.writer.submit.assert_not_called()

    def test_partial_or_zero_fok_keeps_global_hold(self):
        self.assertEqual(self.start_q(),"PENDING")
        self.success()
        self.assertEqual(self.coordinator.advance(self.qroute),"PENDING")
        self.market_settlement(self.qmarket,"failed")
        self.assertEqual(self.coordinator.advance(self.qroute),"INCOMPLETE")
        self.assertEqual(len(self.journal.open()),1)
        self.qmarket.port.submit.assert_called_once()

    def test_confirmed_failure_retry_delay_and_new_nonce(self):
        self.assertEqual(self.start_q(),"PENDING")
        self.result.return_value=Settlement(False,0,0,9_000_000)
        self.assertEqual(self.coordinator.advance(self.qroute),"RETRY_WAIT")
        self.assertEqual(self.coordinator.advance(self.qroute),"RETRY_WAIT")
        self.clock.now+=5
        self.rpc.head["timestamp"]=hex(self.clock())
        self.rpc.reads["eth_getTransactionCount"]="0x2"
        self.rpc.reads["pending"]="0x2"
        self.assertTrue(self.manager.refresh())
        self.assertEqual(self.coordinator.advance(self.qroute),"PENDING")
        self.assertEqual(len(self.signed),2)
        self.assertEqual(self.coordinator.advance(self.qroute),"FAILED")
        self.assertFalse(self.journal.open())
        self.qmarket.port.submit.assert_not_called()

    def test_concurrent_financial_admission_only_one(self):
        barrier=Barrier(2)
        results=[]
        qp=self.qs.plan("buy",D(10000));qm=self.qmarket.plan("sell",D(10000))
        mp=self.metis.plan("buy",D(50));mm=self.mmarket.plan("sell",D(50))
        def task(route,first,second):
            barrier.wait()
            results.append(self.coordinator.start(route,"buy",first,second))
        threads=[Thread(target=task,args=(r,a,b)) for r,a,b in ((self.qroute,qp,qm),(self.mroute,mp,mm))]
        for t in threads:t.start()
        for t in threads:t.join(5)
        self.assertCountEqual(results,["PENDING","BUSY"])
        self.assertEqual(len(self.journal.open()),1)

    def test_insufficient_shared_account_and_wrong_uid(self):
        self.qmarket.available.return_value[self.qmarket.base]=D(9999)
        self.assertEqual(self.start_q(),"INSUFFICIENT")
        self.assertFalse(self.journal.open())
        self.writer.submit.assert_not_called()
        with self.assertRaises(ValueError):
            SharedJournal(self.paths,"2",lambda:True)
        # Existing legacy inspector refuses integrated markers.
        self.assertEqual(NetSwapJournal({k:self.paths[k] for k in ("kucoin","netswap")},read_only=True)
                         .inspect()["kucoin"],"shared_coordinator_required")

    def test_fok_after_quote_expiry_preserves_frozen_identity_and_limit(self):
        self.assertEqual(self.start_q(),"PENDING")
        trade=self.journal.trade(self.qroute.name)
        frozen=json.loads(self.journal.shared(trade["id"])["completion"])
        self.clock.now+=16
        self.rpc.head["timestamp"]=hex(self.clock())
        self.success()
        self.assertIsNone(self.cache.read(self.requests[1]))
        self.assertEqual(self.coordinator.advance(self.qroute),"PENDING")
        self.qmarket.port.submit.assert_called_once_with(frozen["proof"]["payload"])

    def test_corrupted_polygon_link_fails_closed(self):
        self.assertEqual(self.start_q(),"PENDING")
        with sqlite3.connect(self.paths["quickswap"]) as db:
            db.execute("UPDATE quickswap_attempt SET anchor=?",("0x"+"cd"*32,))
        self.assertNotEqual(self.journal.inspect()["quickswap"],"complete_resolved")
        with self.assertRaises(ValueError):
            SharedJournal(self.paths,"1",lambda:True,wall=self.clock)

    def test_peer_scans_while_other_route_has_pending_swap(self):
        self.assertEqual(self.start_q(),"PENDING")
        before=list(self.rest.calls)
        worker=NormalWorker(self.mroute,self.coordinator)
        self.assertEqual(worker.tick(),"OBSERVED")
        self.metis.observe.assert_called_once()
        self.assertEqual(len(worker.last),2)
        self.assertEqual(self.rest.calls,before)
        self.assertEqual(len(self.journal.open()),1)

    def test_partial_fok_keeps_global_hold(self):
        self.assertEqual(self.start_q(),"PENDING")
        self.success()
        self.assertEqual(self.coordinator.advance(self.qroute),"PENDING")
        self.market_settlement(self.qmarket,"partial")
        self.assertEqual(self.coordinator.advance(self.qroute),"INCOMPLETE")
        self.qmarket.port.submit.assert_called_once()

    def test_legacy_journal_records_preserved_and_old_writer_blocked(self):
        d=self.root/"legacy"
        d.mkdir()
        paths={n:d/n for n in self.paths}
        MetisJournal(paths["netswap"])
        Orders(paths["kucoin"],Mock(),Mock())
        PolygonJournal(paths["quickswap"],initialize=True)
        old=NetSwapJournal({k:paths[k] for k in ("kucoin","netswap")})
        old.start("old","METIS","buy",self.mroute.policy.record(),(self.metis.base,),{}, {})
        old.finish("old","ABORTED")
        combined=SharedJournal(paths,"1",lambda:True,wall=self.clock)
        with combined._connect(combined.path) as db:
            row=db.execute("SELECT id,state,disposition FROM arb_trades WHERE id='old'").fetchone()
            self.assertEqual(tuple(row),("old","ABORTED",'{"no_send": true}'))
        with self.assertRaises(RuntimeError):
            NetSwapJournal({k:paths[k] for k in ("kucoin","netswap")})
        with self.assertRaises(Unavailable):
            Orders(paths["kucoin"],Mock(),Mock())

    def test_bind_real_adapters_one_authenticated_account_and_separate_feed(self):
        from dex.netswap import NetSwap, Settings as MetisSettings
        from dex.netswap.config import M_USDT
        creds=Credentials("fixture-key","fixture-secret","fixture-pass")
        private=Mock()
        private.credentials=creds
        private.request.return_value={"uid":"1","permission":"General,Spot"}
        account=KuCoin(MarketSettings(),rest=private)
        coordinator=SharedCoordinator(self.journal,lambda:True,lambda:self.mode)
        settings=MetisSettings()
        metis=NetSwap(Mock(),None,settings,stable_token=M_USDT)
        keys=Mock(return_value=FIXTURE_KEY)
        stop=Event()
        specs=(NormalSpec("METIS",metis,WALLET,Mock(),keys,self.requests[0],
                          self.mroute.policy,settings),
               NormalSpec("ORBS/USDC.e",self.dex,WALLET,Mock(),keys,self.requests[1],
                          self.qroute.policy,self.settings,fees=self.qmarket.fees,
                          valuation=lambda r,q:self.fee,token_evidence=lambda q,w:True))
        workers=bind_normal(coordinator,self.manager,account,creds,specs,stop)
        self.assertIs(workers[0].route.market.client,workers[1].route.market.client)
        self.assertIs(workers[0].route.market.cache,workers[1].route.market.cache)
        self.assertEqual(workers[0].route.market.stable,workers[1].route.market.stable)
        keys.assert_not_called()
        private.request.return_value={"uid":"2","permission":"General,Spot"}
        with self.assertRaises(ValueError):
            verify_account(self.manager,account,creds,"1")

    def test_disarmed_mode_and_account_fee_evidence(self):
        self.mode="Dry-Run"
        self.assertEqual(self.start_q(),"DISARMED")
        self.writer.submit.assert_not_called()
        self.qmarket.fees=lambda s,a:None
        with self.assertRaises(Unavailable):
            self.qmarket.plan("sell",D(10000))

    def test_both_paper_workers_share_inventory_no_writer(self):
        # Real QuickSwap leg plus independent synthetic Metis quote builder.
        from dex.netswap.config import Settings as MetisSettings, M_USDT
        metis=Mock()
        metis.settings=MetisSettings()
        metis.stable_token=M_USDT
        q=Mock(amount=50*10**18,buy=1000*10**6,sell=950*10**6,
               received=self.clock(),expires=self.clock()+10,block_hash="fixture")
        q.owner_cost.return_value=D(3)
        metis.quote.return_value=q
        metis._prepare_intent.side_effect=lambda side,*a:Mock(limit=1001*10**6 if side=="BUY" else 949*10**6,value=0)
        workers=bind_dry_run(self.manager,(
            PaperSpec("METIS",metis,self.requests[0],metis.settings,D(".15")),
            PaperSpec("ORBS/USDC.e",self.dex,self.requests[1],self.settings,D(".15"),lambda q:self.fee)),
            self.root/"paper",{"NetSwap":{"METIS":100,"m.USDT":100000},
                "QuickSwap":{"ORBS":100000,"USDC.e":100000,"POL":1},
                "KuCoin":{"METIS":1000,"ORBS":100000,"USDT":100000}})
        self.assertIs(workers[0].ledger,workers[1].ledger)
        self.assertEqual(workers[0].tick(),"filled_dry_run")
        self.assertEqual(workers[1].tick(),"filled_dry_run")
        inv=workers[0].ledger.inventory()
        self.assertEqual(inv["KuCoin"]["METIS"],D(950))
        self.assertEqual(inv["KuCoin"]["ORBS"],D(90000))
        self.assertFalse(self.journal.open())
        self.writer.submit.assert_not_called()
        self.assertEqual(self.rest.calls.count(("depth","ORBS-USDT")),1)
