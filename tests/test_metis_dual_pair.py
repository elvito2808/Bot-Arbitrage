from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from arbitrage import Evidence, Leg, ZERO
from dex.netswap.client import Balances, NetSwap, Quote
from dex.netswap.config import FACTORY, METIS, M_USDC, NATIVE_SCALE, Settings, USDC_PAIR
from dex.saucerswap.rpc import RpcError
from metis_simulation import DualPairMetisWorker
from paper_trading import PaperLedger, paper_summary
from test_netswap import WALLET


class DualPairMetisTests(unittest.TestCase):
    def setUp(self):
        self.now = 10
        self.dex = NetSwap(Mock(), None, clock=lambda: self.now)
        self.dex.connect = Mock()
        self.dex.balances = Mock(return_value=Balances(75 * NATIVE_SCALE, 200 * 10**6, 0))
        self.dex.usdc_balance = Mock(return_value=300 * 10**6)
        self.dex.pool_quote = Mock(side_effect=lambda: self.quote(self.dex.settings, 90, 89))
        self.dex.usdc_pool_quote = Mock(side_effect=lambda settings: self.quote(settings, 85, 84))
        self.market = Mock()
        self.worker = DualPairMetisWorker(self.dex, WALLET, self.market)
        self.worker._market_leg = Mock(side_effect=self.market_leg)

    def quote(self, settings, buy, sell):
        return Quote(int(settings.amount * NATIVE_SCALE), buy * 10**6, sell * 10**6, 0, 0, 3,
                     "latest", "", self.now, self.now + settings.quote_validity)

    def market_leg(self, meta, book, side, amount):
        total = Decimal(101 if side == "buy" else 100)
        required = (("USDT", total),) if side == "buy" else (("METIS", amount),)
        return Leg("KuCoin", "METIS", "USDT", side, amount, amount, total, total, ZERO, ZERO,
                   None, None, required, "test book", self.now, self.now + 30,
                   Evidence.INDICATIVE, source_timestamp=self.now, asset_costs=())

    def paper(self, path, metis, *, usdc=True, reset=False):
        balances = {"NetSwap": {"METIS": Decimal(0), "m.USDT": Decimal(200)},
                    "KuCoin": {"METIS": Decimal(metis), "USDT": Decimal(0)}}
        if usdc:
            balances["NetSwap"]["m.USDC"] = Decimal(300)
        self.worker.paper_ledger = PaperLedger(path, balances, reset_on_shortfall=reset)

    def test_exact_reserve_math_and_pair_metadata(self):
        reserves = (100_000 * NATIVE_SCALE, 900_000 * 10**6, 1)
        with patch.object(self.dex, "_call", return_value=(reserves[1], reserves[0], reserves[2])), \
                patch.object(self.dex, "_chain"), patch.object(self.dex, "_calls") as calls:
            calls.return_value = (reserves, FACTORY, METIS, M_USDC, 18, 6, 3)
            usdc_quote = NetSwap.usdc_pool_quote(self.dex, Settings())
            self.assertEqual(usdc_quote, NetSwap.pool_quote(self.dex))
            self.assertEqual(usdc_quote.amount, 50 * NATIVE_SCALE)
            self.assertGreater(usdc_quote.buy, 450 * 10**6)
            self.assertLess(usdc_quote.sell, 450 * 10**6)
            self.assertIn((USDC_PAIR, "getReserves"), calls.call_args.args[1])
            calls.return_value = (reserves, FACTORY, M_USDC, METIS, 18, 6, 3)
            with self.assertRaises(RpcError):
                NetSwap.usdc_pool_quote(self.dex, Settings())

    def test_best_profit_wins_when_shared_balance_covers_only_one(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "paper.sqlite3"
            self.paper(path, 50, reset=True)
            cycle = self.worker.tick()
            self.assertEqual(len(cycle.directions), 4)
            self.market.snapshot.assert_called_once_with("METIS-USDT")
            self.assertEqual(self.worker._market_leg.call_count, 2)
            daily, = paper_summary(path)["daily_utc"].values()
            self.assertEqual(daily["trades"], 1)
            self.assertEqual(set(daily["workers"]), {"METIS/m.USDC"})
            self.assertEqual(paper_summary(path)["balances"]["KuCoin"]["METIS"], "0")

    def test_two_fills_and_stable_inventory_is_not_interchangeable(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "paper.sqlite3"
            self.paper(path, 100, usdc=False)
            self.paper(path, 100)
            self.worker.tick()
            summary = paper_summary(path)
            daily, = summary["daily_utc"].values()
            self.assertEqual(daily["trades"], 2)
            self.assertEqual(set(daily["workers"]), {"METIS", "METIS/m.USDC"})
            self.assertEqual(summary["balances"]["NetSwap"], {"METIS": "100", "m.USDT": "110", "m.USDC": "215"})
            self.paper(path, 100)
            self.assertEqual(paper_summary(path)["balances"], summary["balances"])

    def test_threshold_freshness_and_route_failure(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "paper.sqlite3"
            self.paper(path, 100)
            self.worker.control("RELOAD", {"profit_threshold": Decimal(10)})
            self.dex.usdc_pool_quote.side_effect = RpcError("synthetic pool failure")
            results = dict(self.worker.tick().directions)
            self.assertEqual(results["NetSwap buy / KuCoin sell"].estimated_profit, Decimal(10))
            self.assertFalse(results["NetSwap buy / KuCoin sell"].estimated_above_threshold)
            self.assertEqual(results["NetSwap m.USDC buy / KuCoin sell"].status, "unknown")
            self.assertFalse(paper_summary(path)["daily_utc"])

            stale = replace(self.quote(self.dex.settings, 90, 89), expires=self.now)
            self.dex.pool_quote.side_effect = None
            self.dex.pool_quote.return_value = stale
            self.assertTrue(all(result.status == "unknown" for _, result in self.worker.tick().directions))

    def test_independent_volume_reload_and_periodic_balances(self):
        with self.assertRaises(ValueError):
            self.worker.control("RELOAD", {"mode": "Normal", "usdc": {"amount": "25"}})
        self.assertEqual(self.worker.usdc_settings.amount, 50)
        self.worker.control("RELOAD", {"usdc": {"amount": "25"}})
        self.worker.tick()
        self.assertEqual({call.args[3] for call in self.worker._market_leg.call_args_list}, {25, 50})
        self.assertEqual(self.worker._snapshots["NetSwap"].available["m.USDC"], Decimal(300))
        self.now += 299
        self.worker.tick()
        self.dex.balances.assert_called_once()
        self.now += 1
        self.worker.tick()
        self.assertEqual(self.dex.balances.call_count, 2)
