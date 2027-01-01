"""Owner-approved QuickSwap/NetSwap managed-cycle parity, synthetic RPC only."""
from dataclasses import replace
from decimal import Decimal as D
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from arbitrage import BalanceSnapshot, evaluate
from dex.quickswap.client import QuickSwap
from dex.quickswap.config import PAIR
from dex.quickswap.execution import Settings
from dex.quickswap.paper import paper_leg
from network_read import TransportError
from paper_trading import PaperLedger
from rpc import RpcError
from shared_workers import PaperWorker, paper_market
from shared_projection import Projection
from test_quickswap import Polygon
from test_kucoin_price_manager import Clock


class ParityTests(TestCase):
    def setUp(self):
        self.clock = Clock()
        self.rpc = Polygon()
        self.rpc.head["timestamp"] = hex(self.clock())
        self.dex = QuickSwap(self.rpc, clock=self.clock)

    def test_initial_qualification_then_three_rpc_calls_and_local_paper(self):
        first = self.dex.observe_market()
        self.assertTrue(first.router_matched)
        self.assertEqual(len(self.rpc.seen), 18)
        self.rpc.seen.clear()
        q = self.dex.observe_market()
        self.assertFalse(q.router_matched)
        self.assertEqual((q.buy, q.sell), (first.buy, first.sell))
        self.assertEqual([r[0] for r in self.rpc.seen],
                         ["eth_getBlockByNumber", "eth_call", "eth_getBlockByNumber"])
        self.assertEqual(self.rpc.seen[1][1]["data"], "0x0902f1ac")
        self.rpc.seen.clear()
        for side in ("buy", "sell"):
            leg = paper_leg(self.dex, Settings(5*10**17, 5*10**18), None, q, side,
                            clock=self.clock, owner_fixed=True)
            self.assertFalse(leg.bound_available)
            self.assertEqual(leg.observed_cost, D("0.004471"))
        self.assertFalse(self.rpc.seen)

    def test_transport_cache_original_expiry_then_reconnect(self):
        q = self.dex.observe_market()
        self.clock.now += 3
        with patch.dict(self.rpc.calls, getReserves=TransportError("fixture")):
            fallback = self.dex.observe_market()
            self.assertEqual(fallback, replace(q, cached_fallback=True))
            self.assertTrue(self.dex.disconnected)
            self.clock.now = q.expires
            self.rpc.head["timestamp"] = hex(self.clock())
            with self.assertRaises(TransportError):
                self.dex.observe_market()
        self.rpc.seen.clear()
        new = self.dex.observe_market()
        self.assertEqual(self.rpc.seen[0][0], "eth_chainId")
        self.assertFalse(new.cached_fallback)
        self.assertFalse(self.dex.disconnected)
        self.assertFalse(any(row[0]=="eth_getCode" for row in self.rpc.seen))

    def test_invalid_identity_reorg_zero_liquidity_do_not_use_cache(self):
        for kind in ("chain", "block", "reserves"):
            with self.subTest(kind=kind):
                dex = QuickSwap(self.rpc, clock=self.clock)
                dex.observe_market()
                if kind == "chain":
                    dex.disconnected = True
                    patcher = patch.dict(self.rpc.reads, eth_chainId="0x1")
                elif kind == "block":
                    patcher = patch.dict(self.rpc.reads, canonical=dict(self.rpc.head, hash="0x"+"cd"*32))
                else:
                    patcher = patch.dict(self.rpc.calls, getReserves=(0, 0, 0))
                with patcher, self.assertRaises(RpcError):
                    dex.observe_market()
                self.assertIsNone(dex.cached)
                self.assertFalse(dex.validated)
                self.rpc.seen.clear()
                self.assertTrue(dex.observe_market().router_matched)
                self.assertEqual(self.rpc.seen[0][0], "eth_chainId")

    def test_failed_initial_qualification_and_changed_pair_no_cached_fallback(self):
        with patch.dict(self.rpc.calls, getReserves=TransportError("fixture")), self.assertRaises(TransportError):
            self.dex.observe_market()
        self.assertIsNone(self.dex.cached)
        self.dex.observe_market()
        self.dex.pair = replace(PAIR, amount=PAIR.amount//2)
        with patch.dict(self.rpc.calls, getReserves=TransportError("fixture")), self.assertRaises(TransportError):
            self.dex.observe_market()
        self.assertIsNone(self.dex.cached)

    def test_estimated_admission_with_bound_below_threshold_and_sufficient_funds(self):
        """Real paper evaluator and ledger: estimate .337615 but bound negative."""
        q = self.dex.observe_market()
        settings = Settings(5*10**17, 5*10**18)
        def leg(q, side):
            return paper_leg(self.dex, settings, None, q, side, clock=self.clock, owner_fixed=True)
        dex_sell = leg(q, "sell")
        # Full-volume synthetic quotes; observed cost on the CEX is explicitly
        # separated, and a worse order limit makes bounded profit negative.
        gross = dex_sell.gross-dex_sell.observed_cost-D("0.337615")-D("1")
        buy = Mock(fee_currency="USDT", size=D(10000), gross=gross,
                   bound=gross+D("2"), fee=D("1"), fee_usdt=D("1"), fee_bound=D("1.1"))
        sell = Mock(fee_currency="USDT", size=D(10000), gross=gross-D("10"),
                    bound=gross-D("12"), fee=D("1"), fee_usdt=D("1"), fee_bound=D("1.1"))
        frame = Mock(buy=buy, sell=sell, amount=D(10000), symbol="ORBS-USDT",
                     published_mono=self.clock(), expires_mono=self.clock()+10, exchange_ms=123)
        inventory = {"NetSwap":{"METIS":D(3000),"m.USDT":D(5000)},
                     "QuickSwap":{"ORBS":D(100000),"USDC.e":D(5000),"POL":D(20)},
                     "KuCoin":{"METIS":D(3000),"ORBS":D(100000),"USDT":D(15000)}}
        cex_buy = paper_market(frame, "buy", self.clock)
        snapshots = {k:BalanceSnapshot(v,self.clock(),self.clock()+10) for k,v in inventory.items()}
        bounded = evaluate(cex_buy,replace(dex_sell,bound_available=True),snapshots,D(".2"),clock=self.clock)
        self.assertEqual(bounded.estimated_profit,D(".337615"))
        self.assertLess(bounded.bounded_profit,D(".2"))
        with TemporaryDirectory() as tmp:
            ledger = PaperLedger(Path(tmp)/"paper", inventory, reset_on_shortfall=False)
            cache = Mock()
            cache.read.return_value = frame
            worker = PaperWorker("ORBS/USDC.e",self.dex.observe_market,leg,Mock(),cache,ledger,
                                 D(".2"),clock=self.clock)
            self.assertEqual(worker.tick(),"filled_dry_run")
            self.assertEqual(ledger.inventory()["QuickSwap"]["ORBS"],D(90000))
            self.assertEqual(ledger.inventory()["KuCoin"]["ORBS"],D(110000))
            self.assertEqual(ledger.inventory()["QuickSwap"]["POL"],D("19.5"))
            self.assertEqual(worker.tick(),"OBSERVED") # same observation cannot double fill
            self.assertEqual(ledger.inventory()["QuickSwap"]["ORBS"],D(90000))

    def test_fallback_projection_does_not_refresh_price_or_report_rpc_success(self):
        q = self.dex.observe_market()
        p = Projection.__new__(Projection)
        p.cycle_records = {}
        p.loggers = {}
        sink = Mock()
        p.sink = Mock(return_value=sink)
        with patch("shared_projection.notify.health") as health:
            p.quote("ORBS/USDC.e",replace(q,cached_fallback=True),None,None,15)
            health.assert_called_once_with("QuickSwap","Read failed")
        sent = [(call.args[0],call.args[1]) for call in sink.send.call_args_list]
        price = next(v for k,v in sent if k=="quote")
        self.assertEqual((price["observed_at"],price["expires_at"]),(q.timestamp,q.expires))
        self.assertEqual(next(v for k,v in sent if k=="health")["status"],"failed")
