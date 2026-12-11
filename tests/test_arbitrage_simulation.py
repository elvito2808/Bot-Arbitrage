from dataclasses import replace
from decimal import Decimal as D
import logging
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import Mock, patch

from arbitrage import BalanceSnapshot, Evidence, Leg, evaluate
from dex.saucerswap import SaucerSwap
from dex.saucerswap.execution import Fee
from dex.saucerswap.rpc import ReadOnlyRpc
from hbar_simulation import CEX, DEX, IntegratedHbarWorker, NativeCosts
from kucoin.client import FeePolicy, KuCoin
from kucoin.transport import Unavailable
from logging_utils import worker_logging
from main_bot import _run_workers_cli
from test_kucoin import HBAR, Rest
from test_saucerswap import ACCOUNT, Relay


class EvaluationTest(unittest.TestCase):
    def setUp(self):
        self.now = 10
        self.buy = Leg("NetSwap", "METIS", "m.USDT", "buy", D(50), D(50), D(500), D("500.1"),
                       D(1), D(1), None, None, (("m.USDT", D(501)), ("METIS", D(1))),
                       "Router", 9, 14, Evidence.VERIFIED, embedded=("pool fee",))
        self.sell = Leg("KuCoin", "METIS", "USDT", "sell", D(50), D(50), D(504), D("503.25"),
                        D(2), D(2), "USDT", D(2), (("METIS", D(50)),), "WS", 9, 15, Evidence.VERIFIED)
        self.balances = {
            "NetSwap": BalanceSnapshot({"m.USDT": D(550), "METIS": D(1)}, 0, 300),
            "KuCoin": BalanceSnapshot({"METIS": D(50)}, 2, 302),
        }

    def assess(self, buy=None, sell=None, balances=None, clock=None):
        return evaluate(buy or self.buy, sell or self.sell, self.balances if balances is None else balances,
                        D("0.15"), clock=clock or (lambda: self.now))

    def test_generic_stables_strict_equality_and_both_profits(self):
        result = self.assess()
        self.assertEqual((result.profit, result.bounded_profit), (D(1), D(".15")))
        self.assertEqual(result.status, "below_threshold")
        with_profit = self.assess(sell=replace(self.sell, limit=D("503.250001")))
        self.assertEqual(with_profit.status, "evidence_qualified_hypothetical")
        below = self.assess(sell=replace(self.sell, limit=D("503.249999")))
        self.assertFalse(below.above_threshold)

    def test_indicative_partial_and_funds_insufficient_preserve_profit(self):
        market = replace(self.sell, limit=D(504), evidence=Evidence.INDICATIVE)
        self.assertEqual(self.assess(sell=market).status, "indicative")
        missing = self.assess(sell=replace(market, evidence=Evidence.PARTIAL, notes=("L1 unknown",)))
        self.assertIsNone(missing.profit)
        self.assertEqual(missing.subtotal, D(1))
        shortage = self.assess(sell=market, balances=self.balances | {
            "KuCoin": BalanceSnapshot({"METIS": D(49)}, 1, 301)
        })
        self.assertEqual(shortage.status, "insufficient_funds")
        self.assertEqual(shortage.profit, D(1))
        self.assertIn("insufficient METIS", shortage.reasons[0])

    def test_invalid_pair_volume_amount_and_expiry_are_unknown(self):
        for changes in ({"base": "HBAR"}, {"target": D(49)}, {"gross": D("NaN")},
                        {"gross_base": D(49)}, {"expires": 10}, {"received": 11}, {"expires": "15"},
                        {"stable": "EUR"}, {"limit": D(505)}):
            with self.subTest(changes=changes):
                self.assertEqual(self.assess(sell=replace(self.sell, **changes)).status, "unknown")
        times = iter((10, 14))
        self.assertEqual(self.assess(clock=lambda: next(times)).status, "unknown")

    def test_balance_timestamps_missing_and_duplicate_required_asset(self):
        stale = self.balances | {"KuCoin": BalanceSnapshot({"METIS": D(50)}, 1, 10)}
        self.assertEqual(self.assess(balances=stale).funding, "unknown")
        buy = replace(self.buy, required=self.buy.required + (("METIS", D(".1")),))
        self.assertEqual(self.assess(buy=buy).funding, "insufficient")

    def test_base_fee_uses_exact_net_without_separate_deduction(self):
        sell = replace(self.sell, gross_base=D(49), fee_currency="METIS", fee_amount=D(1),
                       observed_cost=D(0), bounded_cost=D(0),
                       embedded=("base fee reflected in gross size",))
        self.assertEqual(self.assess(sell=sell).profit, D(3))
        self.assertEqual(self.assess(sell=replace(sell, fee_amount=D(2))).status, "unknown")


class HbarSimulationTest(unittest.TestCase):
    def setUp(self):
        self.now = 1800000000.0
        self.events = []
        self.relay = Relay()
        original = self.relay

        def relay(method, *args):
            self.events.append(("dex", method))
            if method == "eth_call" and args[1] == "latest":
                args = (args[0], "0x9")
            return original(method, *args)

        self.dex = SaucerSwap(relay, clock=lambda: self.now, wall_clock=lambda: self.now)
        self.rest = Rest(lambda: self.now)
        rest_request = self.rest.request

        def request(method, symbol=None):
            self.events.append(("kucoin", method))
            return rest_request(method, symbol)

        self.rest.request = request
        self.market = KuCoin(rest=self.rest, clock=lambda: self.now, wall=lambda: self.now)

    def worker(self, **options):
        return IntegratedHbarWorker(self.dex, ACCOUNT, self.market, **options)

    def full(self, quote, swap):
        return NativeCosts(quote.block_hash, swap.side, quote.hbar_units, swap.usdc_limit, True,
                           (("swap", Fee(50000, 100000)),), D("0.001"), Evidence.VERIFIED)

    def test_dex_first_two_directions_partial_without_complete_fees(self):
        worker = self.worker()
        cycle = worker.tick()
        self.assertEqual([x.status for _, x in cycle.directions], ["partial", "partial"])
        self.assertTrue(all(x.profit is None and x.subtotal is not None for _, x in cycle.directions))
        self.assertLess(self.events.index(("dex", "eth_blockNumber")), self.events.index(("kucoin", "depth")))
        self.assertNotIn(("kucoin", "balances"), self.events)
        self.assertTrue(set(self.relay.methods) <= ReadOnlyRpc.METHODS)

    def test_relay_estimate_can_be_reported_but_never_completes_native_cost(self):
        first = self.worker(relay_fee_diagnostic=True).tick().directions[0][1]
        self.assertEqual(first.status, "partial")
        self.assertIn("relay gas estimate shown separately", " ".join(first.reasons))
        self.assertIn(("dex", "eth_estimateGas"), self.events)
        self.assertIsNone(first.profit)

    def test_public_indicative_fee_proof_cannot_be_full_even_with_native_fees(self):
        worker = self.worker(native_costs=self.full, private_balances=True)
        first = worker.tick().directions[0][1]
        self.assertEqual((first.status, first.evidence, first.funding),
                         ("indicative", Evidence.INDICATIVE, "unknown"))
        self.assertIsNotNone(first.profit)

    def test_defensible_verified_hypothetical_needs_strict_threshold_and_funds(self):
        worker = self.worker(native_costs=self.full, private_balances=True, verified_account_fees=True,
                             fee_policies={"buy": FeePolicy("quote"), "sell": FeePolicy("quote")})
        first, other = [value for _, value in worker.tick().directions]
        self.assertEqual(first.status, "evidence_qualified_hypothetical")
        self.assertGreater(first.profit, first.bounded_profit)
        self.assertEqual(other.status, "below_threshold")
        self.assertIsNotNone(other.profit)

    def test_held_funds_excluded_and_reserve_shortage_still_reports_profit(self):
        self.rest.rows[0].update({"available": "10", "holds": "99990", "balance": "100000"})
        worker = self.worker(native_costs=self.full, private_balances=True, verified_account_fees=True,
                             fee_policies={"buy": FeePolicy("quote"), "sell": FeePolicy("quote")})
        result = worker.tick().directions[0][1]
        self.assertEqual(result.status, "insufficient_funds")
        self.assertIsNotNone(result.profit)
        self.assertIn("KuCoin: insufficient HBAR", " ".join(result.reasons))
        self.dex.settings = replace(self.dex.settings, reserve=D(20001))
        result = worker.tick().directions[0][1]
        self.assertIn("SaucerSwap: insufficient HBAR", " ".join(result.reasons))

    def test_independent_periodic_reads_and_failed_refresh_invalidate(self):
        worker = self.worker(private_balances=True, native_costs=self.full)
        worker.tick()
        self.now += 10
        worker.tick()
        self.now += 289
        worker.tick()
        self.assertEqual(self.events.count(("dex", "eth_getBalance")), 1)
        self.assertEqual(self.events.count(("kucoin", "balances")), 1)
        self.now += 1
        self.rest.rows[0]["balance"] = "1"
        self.assertEqual(worker.tick().directions[0][1].funding, "unknown")
        self.assertEqual(self.events.count(("dex", "eth_getBalance")), 2)
        self.assertEqual(self.events.count(("kucoin", "balances")), 2)
        self.assertIn(DEX, worker._snapshots)
        self.assertNotIn(CEX, worker._snapshots)
        self.now += 1
        worker.tick()
        self.assertEqual(self.events.count(("kucoin", "balances")), 2)

    def test_unproven_approval_or_association_cost_remains_partial(self):
        self.relay.set_contract(self.dex.usdc, "allowance", 0)
        worker = self.worker(native_costs=self.full)
        first = worker.tick().directions[0][1]
        self.assertEqual(first.status, "partial")
        self.assertIn("approval required", " ".join(first.reasons))

        def all_fees(quote, swap):
            return replace(self.full(quote, swap), associated=False, operations=(
                ("swap", Fee(50000, 100000)), ("associate_usdc", Fee(10000, 20000)),
                ("approve_usdc", Fee(10000, 20000)),
            ))

        worker.native_costs = all_fees
        result = worker.tick().directions[0][1]
        self.assertIsNotNone(result.profit)
        self.assertIn("associate_usdc, approve_usdc", " ".join(result.reasons))

    def test_excessive_allowance_and_fee_cap_block_hypothetical(self):
        self.relay.set_contract(self.dex.usdc, "allowance", 5001 * 10**6)
        worker = self.worker(native_costs=self.full)
        first = worker.tick().directions[0][1]
        self.assertEqual(first.funding, "insufficient")
        self.assertIn("allowance policy exceeded", " ".join(first.reasons))
        worker.native_costs = lambda q, s: replace(self.full(q, s), operations=(("swap", Fee(1, 10**8 + 1)),))
        self.assertEqual(worker.tick().directions[0][1].status, "partial")

    def test_kcs_requires_separate_funding_and_sell_remains_partial(self):
        policy = FeePolicy("KCS", D(".001"), D(10), self.now + 5)
        self.rest.rows[-1].update({"available": "0", "holds": "100", "balance": "100"})
        worker = self.worker(native_costs=self.full, private_balances=True, verified_account_fees=True,
                             fee_policies={"buy": policy, "sell": policy})
        first, second = [value for _, value in worker.tick().directions]
        self.assertEqual(first.status, "partial")
        self.assertIn("no enforceable upper bound", " ".join(first.reasons))
        self.assertIn("insufficient KCS", " ".join(second.reasons))
        self.assertIsNotNone(second.profit)

    def test_hbar_kucoin_base_fee_matches_net_in_both_directions(self):
        policy = FeePolicy("base", D(".001"))
        worker = self.worker(verified_account_fees=True, fee_policies={"buy": policy, "sell": policy})
        meta, book = self.market.symbol(HBAR), self.market.snapshot(HBAR)
        buy = worker._market_leg(meta, book, "buy", D(999))
        sell = worker._market_leg(meta, book, "sell", D(1001))
        self.assertEqual((buy.target, buy.gross_base, buy.observed_cost), (D(999), D(1000), D(0)))
        self.assertEqual((sell.target, sell.gross_base, sell.observed_cost), (D(1001), D(1000), D(0)))
        self.assertEqual(sell.required, (("HBAR", D(1001)),))

    def test_read_only_reload_preserves_previous_configuration(self):
        worker = self.worker()
        for changes in ({"mode": "Normal", "amount": D(500)}, {"amount": D(0)}, {"rpc": "secret"}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                worker.control("RELOAD", changes)
        self.assertEqual(worker.dex.settings.amount, D(10000))
        self.assertEqual(worker.control("RELOAD", {"amount": D(500), "interval": 12}), "APPLIED")
        # Update the synthetic provider for the requested new exact volume.
        self.relay.set_contract(self.dex.router, "getAmountsIn", (245000000, 500 * 10**8))
        self.relay.set_contract(self.dex.router, "getAmountsOut", (500 * 10**8, 240000000))
        result = worker.tick()
        self.assertEqual(result.dex_quote.amount, D(500))
        self.assertEqual(result.directions[0][1].subtotal, D("249.505"))

    def test_stale_and_inadequate_depth_skip_without_refresh(self):
        worker = self.worker(private_balances=True)
        book = self.rest.depth
        self.rest.depth = lambda: book() | {"asks": [["1", "10"]]}
        first, second = [value for _, value in worker.tick().directions]
        self.assertEqual(first.status, "partial")
        self.assertEqual(second.status, "unknown")
        self.now += 5
        self.rest.depth = lambda: book() | {"time": int(self.now * 1000) - 6000}
        self.assertEqual(worker.tick().directions[0][1].status, "unknown")
        self.assertEqual(self.events.count(("dex", "eth_getBalance")), 1)

    def test_log_rotation_redaction_and_simulation_trade_file_empty(self):
        with TemporaryDirectory() as folder:
            logger, trades = worker_logging("HBAR", folder, "DEBUG")
            self.addCleanup(lambda: [handler.close() for item in (logger, trades) for handler in item.logger.handlers])
            for handler in logger.logger.handlers:
                if type(handler) is logging.StreamHandler:
                    handler.setLevel(logging.CRITICAL)
            worker = self.worker(private_balances=True, logger=logger)
            self.market.balances = Mock(side_effect=Unavailable("synthetic-secret"))
            worker.tick()
            path = Path(folder) / "HBAR"
            report = (path / "arbitrage_bot.log").read_text()
            self.assertIn("threshold=0.15", report)
            self.assertIn("partial_subtotal", report)
            self.assertIn("no trade", report)
            self.assertNotIn("synthetic-secret", report)
            self.assertEqual((path / "trades.log").read_text(), "")


class LifecycleTest(unittest.TestCase):
    def test_cli_joins_public_feed_and_builds_no_metis_worker(self):
        started, stopped = Event(), Event()
        worker = Mock(symbol=HBAR)

        def feed(stop, logger, *, symbols):
            self.assertEqual(symbols, (HBAR,))
            started.set()
            stop.wait(2)
            stopped.set()

        worker.market.run.side_effect = feed

        def run(stop):
            self.assertTrue(started.wait(2))
            stop.set()

        worker.run.side_effect = run
        with patch("sys.argv", ["main_bot", "--integrated-hbar"]), patch("main_bot.load_dotenv"), patch(
            "main_bot.worker_logging", return_value=(Mock(), Mock())
        ), patch("main_bot._market", return_value=worker.market), patch("main_bot._hbar_worker"), patch(
            "main_bot.IntegratedHbarWorker", return_value=worker
        ), patch("main_bot._metis_worker") as metis, patch("main_bot.signal.signal"):
            self.assertEqual(_run_workers_cli(metis_only=False), 0)
        worker.run.assert_called_once()
        metis.assert_not_called()
        self.assertTrue(stopped.is_set())
