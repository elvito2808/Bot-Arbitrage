from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from decimal import Decimal as D
import errno
import logging
from pathlib import Path
import signal
import socket
from tempfile import TemporaryDirectory
from threading import Barrier, Event, Thread
import unittest
from unittest.mock import Mock, patch

from arbitrage import Evidence
from balance_manager import BalanceManager, Requirement, Resource, startup_admitted
from dex.netswap import Deployment, NetSwap
from dex.netswap.execution import Fee, intent_hash
from dex.netswap.worker import MetisWorker
from dex.netswap.client import runtime_hash
from execution_model import Policy
from rpc import RpcError
from kucoin.client import FeePolicy, KuCoin
from kucoin.config import TOPIC
from kucoin.transport import Unavailable
from kucoin.worker import QuoteWorker
from logging_utils import worker_logging
from main_bot import _run_workers_cli, run_workers
from dex.netswap.simulation import IntegratedMetisWorker
from paper_trading import PaperLedger, paper_summary
from simulation_reporting import SimulationReport
from test_kucoin import TEST, METIS, Rest
from test_netswap import PAIR, WALLET, Relay
from workers import Worker


def resolved():
    return dict.fromkeys(("netswap", "kucoin"), "complete_resolved")


class ReservationTest(unittest.TestCase):
    def setUp(self):
        self.now = 10
        self.manager = BalanceManager(resolved, clock=lambda: self.now)
        self.usdt = Resource("kucoin", "spot-1", "classic-spot", "usdt")
        self.kcs = Resource("KuCoin", "spot-1", "CLASSIC-SPOT", "KCS")
        self.usdc = Resource("fixture", WALLET, "fixture-chain", "usdc")
        self.musdt = Resource("netswap", WALLET, "metis", "m.USDT")
        self.publish({self.usdt: D(100), self.kcs: D(1), self.usdc: D(100), self.musdt: D(100)})

    def publish(self, values):
        self.assertTrue(self.manager.publish(self.manager.begin_refresh(), values, self.now + 100))

    def need(self, amount, key=None, fee=0, floor=0):
        return Requirement(key or self.usdt, D(amount), D(fee), D(floor))

    def reserve(self, rid, *needs, owner="TEST"):
        return self.manager.reserve(rid, owner, needs, self.now + 5)

    def concurrent(self, first, second):
        barrier = Barrier(3)

        def call(identity, needs):
            barrier.wait(2)
            return self.reserve(identity, *needs, owner=identity)

        with ThreadPoolExecutor(2) as pool:
            a = pool.submit(call, "TEST", first)
            b = pool.submit(call, "METIS", second)
            barrier.wait(2)
            return a.result(2), b.result(2)

    def test_concurrent_first_valid_wins_shared_usdt_and_kcs(self):
        for needs in ((self.need(55, fee=1),), (self.need(1, self.kcs),)):
            with self.subTest(needs=needs):
                votes = self.concurrent(needs, needs)
                self.assertEqual(sum(votes), 1)
                winner = "TEST" if votes[0] else "METIS"
                self.assertTrue(self.manager.cancel(winner, winner))
                # Each reservation identity is single-use.
                self.manager = BalanceManager(resolved, clock=lambda: self.now)
                self.publish({self.usdt: D(100), self.kcs: D(1)})

    def test_concurrent_disjoint_and_sufficiently_funded_resources(self):
        self.assertEqual(self.concurrent((self.need(100, self.usdc), self.need(40)),
                                         (self.need(100, self.musdt), self.need(60))), (True, True))

    def test_all_or_none_duplicate_keys_floor_and_invalid_evidence(self):
        self.assertFalse(self.reserve("multi", self.need(90), self.need(2, self.kcs)))
        self.assertFalse(self.reserve("dupe", self.need(50), self.need(50, fee="0.000001")))
        self.assertTrue(self.reserve("good", self.need(50), self.need(40, floor=10)))
        self.assertFalse(self.reserve("blocked", self.need(1)))
        for value in ("NaN", "Infinity", "-1"):
            with self.assertRaises(ValueError):
                self.reserve("invalid", self.need(value))
        unknown = Resource("kucoin", "other-spot", "CLASSIC-SPOT", "USDT")
        self.assertFalse(self.reserve("different account", self.need(1, unknown)))

    def test_foreign_duplicate_release_and_success_invalidates_inflight_refresh(self):
        self.assertTrue(self.reserve("one", self.need(90)))
        self.assertTrue(self.reserve("one", self.need(90)))
        self.assertFalse(self.manager.cancel("one", "METIS"))
        self.assertTrue(self.manager.dispatch("one", "TEST"))
        self.assertFalse(self.manager.settle("one", "METIS", "success", reconciled=True))
        ticket = self.manager.begin_refresh()
        self.assertTrue(self.manager.settle("one", "TEST", "success", reconciled=True))
        self.assertFalse(self.manager.settle("one", "TEST", "success", reconciled=True))
        self.assertFalse(self.manager.publish(ticket, {self.usdt: D(100)}, self.now + 100))
        self.assertFalse(self.reserve("two", self.need(1)))
        self.publish({self.usdt: D(10)})
        self.assertFalse(self.reserve("two", self.need(11)))
        self.assertTrue(self.reserve("two", self.need(10)))

    def test_dispatched_unknown_partial_timeout_and_unreconciled_failure_keep_hold(self):
        self.assertTrue(self.reserve("one", self.need(99)))
        self.assertTrue(self.manager.dispatch("one", "TEST"))
        self.now += 15
        for outcome in ("unknown", "partial", "timeout"):
            self.assertTrue(self.manager.settle("one", "TEST", outcome, reconciled=True))
            self.assertFalse(self.manager.cancel("one", "TEST"))
            self.assertFalse(self.reserve("two", self.need(2)))
        self.assertFalse(self.manager.settle("one", "TEST", "failure"))
        self.assertTrue(self.manager.settle("one", "TEST", "failure", reconciled=True))
        self.publish({self.usdt: D(98)})
        self.assertTrue(self.reserve("two", self.need(98)))

    def test_predispatch_cancel_expiry_and_expired_snapshot(self):
        self.assertTrue(self.reserve("one", self.need(100)))
        self.assertTrue(self.manager.cancel("one", "TEST"))
        self.assertFalse(self.manager.cancel("one", "TEST"))
        self.assertTrue(self.reserve("two", self.need(100)))
        self.now += 5
        self.assertFalse(self.manager.dispatch("two", "TEST"))
        self.assertTrue(self.reserve("three", self.need(100)))
        self.now += 100
        self.assertFalse(self.reserve("four", self.need(1)))

    def test_restart_discards_volatile_holds_but_admission_fails_closed(self):
        self.assertTrue(self.reserve("one", self.need(100)))
        self.assertTrue(self.manager.dispatch("one", "TEST"))

        def unreadable():
            raise OSError("synthetic unreadable journal")

        for inspect in (unreadable, lambda: {}, lambda: resolved() | {"netswap": "unknown"},
                        lambda: resolved() | {"kucoin": "partial"}):
            self.assertFalse(startup_admitted(inspect))
            self.manager = BalanceManager(inspect, clock=lambda: self.now)
            self.publish({self.usdt: D(100)})
            self.assertFalse(self.reserve("two", self.need(100)))
        self.manager = BalanceManager(resolved, clock=lambda: self.now)
        self.publish({self.usdt: D(100)})
        self.assertTrue(self.reserve("two", self.need(100)))


@patch.dict("kucoin.config.SYMBOLS", {TEST: D(10000)})
class SharedKuCoinTest(unittest.TestCase):
    def setUp(self):
        self.now = 1000
        self.rest = Rest(lambda: self.now)
        self.market = KuCoin(rest=self.rest, clock=lambda: self.now, wall=lambda: self.now)

    def test_single_flight_immutable_available_only_and_no_stale_on_failure(self):
        entered, release = Event(), Event()
        read = self.rest.request

        def block(route, name=None):
            entered.set()
            if not release.wait(2):
                raise TimeoutError
            return read(route, name)

        with patch.object(self.rest, "request", side_effect=block), ThreadPoolExecutor(2) as pool:
            pending = pool.submit(self.market.available_snapshot)
            try:
                self.assertTrue(entered.wait(2))
                self.assertIsNone(pool.submit(self.market.available_snapshot).result(2))
            finally:
                release.set()
            frame = pending.result(2)
        self.assertEqual(self.rest.calls, [("balances", None)])
        self.assertEqual(frame.available["USDT"], D(100000))
        self.assertIs(self.market.available_snapshot(), frame)
        with self.assertRaises(TypeError):
            frame.available["USDT"] = D(1)
        self.now += 300
        with patch.object(self.rest, "request", side_effect=Unavailable):
            with self.assertRaises(Unavailable):
                self.market.available_snapshot()
            self.assertIsNone(self.market.available_snapshot())
        self.now += 300
        self.assertIsNotNone(self.market.available_snapshot())

    def test_independent_symbol_freshness_fallback_and_bad_metadata(self):
        data = self.rest.depth()
        data["timestamp"] = data.pop("time")
        book = self.market.ingest({"type": "message", "subject": "level2",
                                   "topic": TOPIC + TEST, "data": data}, 0)
        self.now += 2
        self.assertIs(self.market.snapshot(TEST), book)
        metis = self.market.snapshot(METIS)
        self.assertEqual(metis.source, "REST")
        self.now += 3
        with patch.object(self.rest, "request", side_effect=Unavailable):
            with self.assertRaises(Unavailable):
                self.market.snapshot(TEST)
            self.assertIs(self.market.snapshot(METIS), metis)
            with self.assertRaises(Unavailable):
                self.market.symbol(TEST)
        self.assertEqual(self.market.symbol(METIS).name, METIS)

    def test_feed_has_one_owner(self):
        stop, entered = Event(), Event()

        def session(*args, **kwargs):
            entered.set()
            stop.wait(2)

        with patch.object(self.market, "_session", side_effect=session) as session_call:
            with ThreadPoolExecutor(1) as pool:
                feed = pool.submit(self.market.run, stop, symbols=(TEST, METIS))
                try:
                    self.assertTrue(entered.wait(2))
                    with self.assertRaises(RuntimeError):
                        self.market.run(stop, symbols=(TEST,))
                finally:
                    stop.set()
                feed.result(2)
            self.assertEqual(session_call.call_args.kwargs["symbols"], (TEST, METIS))
            session_call.assert_called_once()


class MetisSimulationTest(unittest.TestCase):
    def setUp(self):
        self.now = 1000
        self.relay = Relay()
        digest = runtime_hash(self.relay.code)
        self.dex = NetSwap(self.relay, Deployment(PAIR, digest, digest, digest, digest, digest),
                           clock=lambda: self.now, wall_clock=lambda: self.now)
        self.rest = Rest(lambda: self.now)
        self.rest.depth = lambda: {
            "time": int(self.now * 1000), "sequence": "42",
            "asks": [["9.600", "25"], ["9.620", "50"]],
            "bids": [["9.500", "25"], ["9.480", "50"]],
        }
        self.market = KuCoin(rest=self.rest, clock=lambda: self.now, wall=lambda: self.now)

    def worker(self, **kwargs):
        return IntegratedMetisWorker(self.dex, WALLET, self.market, **kwargs)

    def fee(self, intent, wallet, nonce, quote):
        return Fee(100_000, 10**9, 10**14, 2 * 10**14,
                   intent_hash(intent, wallet, nonce), quote.block_hash)

    def test_both_directions_exact_volume_partial_subtotals_and_deployment_gate(self):
        cycle = self.worker().tick()
        self.assertEqual(cycle.dex_quote.amount, 50 * 10**18)
        first, second = (item for _, item in cycle.directions)
        self.assertEqual((first.status, second.status), ("partial", "partial"))
        self.assertEqual(first.subtotal, D("474.025") - D(self.relay.buy) / 10**6)
        self.assertEqual(second.subtotal, D(self.relay.sell) / 10**6 - D("480.981"))
        self.assertIsNone(first.profit)
        self.assertIsNone(second.bounded_profit)
        self.assertNotIn(("balances", None), self.rest.calls)
        self.relay.code = "0x6002"
        self.dex.validated = False
        self.assertTrue(all(result.status == "unknown" for _, result in self.worker().tick().directions))

    def test_public_metis_zero_balance_keeps_both_quote_comparisons(self):
        self.relay.native = 0
        worker = self.worker(public_observation=True)
        with TemporaryDirectory() as directory:
            database = Path(directory) / "paper.sqlite3"
            worker.simulation_report = SimulationReport(Path(directory))
            worker.paper_ledger = PaperLedger(database, {
                "NetSwap": {"METIS": D(0), "m.USDT": D(500)},
                "KuCoin": {"METIS": D(50), "USDT": D(0)},
            })
            cycle = worker.tick()
            report = paper_summary(database)
            day, = report["daily_utc"].values()
            self.assertEqual(day["trades"], 1)
            self.assertEqual(day["pnl_usdt"], cycle.directions[0][1].estimated_profit)
            self.assertEqual(report["balances"]["NetSwap"]["METIS"], "50")
        self.assertEqual(self.relay.methods.count("eth_call"), 10)
        for _, result in cycle.directions:
            self.assertEqual(result.status, "estimated")
            self.assertIsNotNone(result.estimated_profit)
            self.assertTrue(any("gas excluded" in reason for reason in result.reasons))

    def test_public_metis_uses_only_pool_reserves_and_fixed_slippage(self):
        from dex.netswap.client import ABI, calldata
        from dex.netswap.config import PAIR
        from eth_abi import encode

        self.dex.validate()
        def pool_only(method, *args):
            if method == "eth_call" and args[0]["data"] == "0x" + calldata("getReserves").hex():
                self.assertEqual(args[0]["to"], self.dex.pair)
                return "0x" + encode(ABI["getReserves"][1],
                                     (87_277_265_000, 49_470_389 * 10**15, 1)).hex()
            return self.relay(method, *args)

        self.dex.rpc = pool_only
        worker = self.worker(public_observation=True)
        with patch.object(worker, "_refresh_periodic"), patch.object(worker, "_network_estimate", return_value=(None, False)):
            cycle = worker.tick()
        quote = cycle.dex_quote
        self.assertEqual((quote.buy, quote.sell), (88_566_568, 87_858_454))
        self.assertEqual(self.dex.prepare_observation("BUY", quote, WALLET).limit, 89_009_400)
        self.assertEqual(self.dex.prepare_observation("SELL", quote, WALLET).limit, 87_419_162)
        self.assertEqual([result.status for _, result in cycle.directions], ["estimated", "estimated"])

    def test_integrated_cycles_overlap_with_one_account_read(self):
        barrier = Barrier(2)
        peer = self.worker(private_balances=True)
        metis = self.worker(private_balances=True)
        original = self.dex.quote

        def synchronized():
            barrier.wait(2)
            return original()

        with patch.object(self.dex, "quote", side_effect=synchronized), ThreadPoolExecutor(2) as pool:
            other = pool.submit(peer.tick)
            metis_result = pool.submit(metis.tick)
            self.assertEqual(other.result(3).dex_quote.amount, 50 * 10**18)
            self.assertEqual(metis_result.result(3).dex_quote.amount, 50 * 10**18)
        self.assertEqual(self.rest.calls.count(("balances", None)), 1)

    def test_kucoin_base_fee_matches_net_in_both_directions(self):
        policy = FeePolicy("base", D(".001"))
        worker = self.worker(verified_account_fees=True, fee_policies={"buy": policy, "sell": policy})
        self.rest.depth = Rest(lambda: self.now).depth
        meta, book = self.market.symbol(METIS), self.market.snapshot(METIS)
        buy = worker._market_leg(meta, book, "buy", D(999))
        sell = worker._market_leg(meta, book, "sell", D(1001))
        self.assertEqual((buy.target, buy.gross_base, buy.observed_cost), (D(999), D(1000), D(0)))
        self.assertEqual((sell.target, sell.gross_base, sell.observed_cost), (D(1001), D(1000), D(0)))
        self.assertEqual(sell.required, (("METIS", D(1001)),))

    def test_base_fee_gross_net_and_complete_l1_l2_fee_bounds(self):
        observation = Mock()
        observation.nonce.return_value = 3
        observation.estimate.side_effect = self.fee
        self.relay.allowance = 0
        policies = dict.fromkeys(("buy", "sell"), FeePolicy("base", D(".001")))
        worker = self.worker(fee_observation=observation, fee_policies=policies,
                             verified_account_fees=True, private_balances=True)
        cycle = worker.tick()
        self.assertEqual([e.args[0].operation for e in observation.estimate.call_args_list],
                         ["APPROVE", "BUY", "SELL"])
        quote = cycle.dex_quote
        meta = self.market.symbol(METIS)
        book = self.market.snapshot(METIS)
        buy, sell = (worker._market_leg(meta, book, side, D(50)) for side in ("buy", "sell"))
        self.assertGreater(buy.gross_base, buy.target)
        self.assertLess(sell.gross_base, sell.target)
        self.assertEqual((buy.gross_base - buy.fee_amount, sell.gross_base + sell.fee_amount), (D(50), D(50)))
        self.assertEqual((buy.observed_cost, sell.observed_cost), (D(0), D(0)))
        buy_dex = worker._dex_leg(quote, "buy")
        first, second = (result for _, result in cycle.directions)
        self.assertEqual(first.profit, sell.gross - buy_dex.gross - buy_dex.observed_cost)
        self.assertEqual(first.bounded_profit, sell.limit - buy_dex.limit - buy_dex.bounded_cost)
        self.assertEqual(first.evidence, Evidence.INDICATIVE)
        self.assertIsNotNone(second.profit)
        observation.estimate.side_effect = lambda *args: replace(self.fee(*args), l1_maximum=None)
        self.assertTrue(all(result.profit is None for _, result in worker.tick().directions))

    def test_stale_quote_and_balance_are_rejected_without_expiring_other_symbol(self):
        worker = self.worker(private_balances=True)
        original = self.market.snapshot

        def advance(symbol):
            book = original(symbol)
            self.now += 5
            return book

        with patch.object(self.market, "snapshot", side_effect=advance):
            self.assertTrue(all(result.status == "unknown" for _, result in worker.tick().directions))
        self.now += 300
        request = self.rest.request

        def fail_balance(route, name=None):
            if route == "balances":
                raise Unavailable
            return request(route, name)

        with patch.object(self.rest, "request", side_effect=fail_balance):
            cycle = worker.tick()
        self.assertTrue(all(result.funding == "unknown" for _, result in cycle.directions))

    def test_runtime_worker_freezes_reload_and_rejects_ordinary_normal(self):
        market = Mock()
        worker = IntegratedMetisWorker(self.dex, WALLET, market)
        with self.assertRaises(ValueError):
            worker.control("RELOAD", {"mode": "Normal"})
        coordinator = Mock(worker="METIS", pending=False)
        coordinator.session.authorized.return_value = True
        worker.bind_execution(coordinator)
        worker.control("RELOAD", {"mode": "Normal"})
        coordinator.pending = True
        self.assertEqual(worker.control("RELOAD", {"max_loss": D(".01"), "enabled": False}), "DEFERRED")
        worker.tick()
        used = coordinator.cycle.call_args.args[0]
        self.assertIsInstance(used, Policy)
        self.assertEqual(used.max_loss, D(".15"))
        coordinator.pending = False
        worker.tick()
        self.assertEqual(worker.dex.settings.max_loss, D(".01"))
        self.assertFalse(worker.dex.settings.enabled)


    def test_independent_periodic_reads_and_failed_refresh_invalidate(self):
        self.dex.settings = replace(self.dex.settings, balance_interval=300)
        worker = self.worker(private_balances=True)
        worker.tick()
        self.now += 10
        worker.tick()
        self.now += 289
        worker.tick()
        self.assertEqual(self.relay.methods.count("eth_getBalance"), 1)
        self.assertEqual(self.rest.calls.count(("balances", None)), 1)
        self.now += 1
        self.rest.rows[0]["balance"] = "1"
        self.assertEqual(worker.tick().directions[0][1].funding, "unknown")
        self.assertEqual(self.relay.methods.count("eth_getBalance"), 2)
        self.assertEqual(self.rest.calls.count(("balances", None)), 2)
        self.assertIn("NetSwap", worker._snapshots)
        self.assertNotIn("KuCoin", worker._snapshots)
        self.now += 1
        worker.tick()
        self.assertEqual(self.rest.calls.count(("balances", None)), 2)

    def test_read_only_reload_preserves_previous_configuration(self):
        worker = self.worker()
        for changes in ({"mode": "Normal", "amount": D(500)}, {"amount": D(0)}, {"rpc": "secret"}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                worker.control("RELOAD", changes)
        self.assertEqual(worker.dex.settings.amount, D(50))
        self.assertEqual(worker.control("RELOAD", {"amount": D(50), "interval": 12}), "APPLIED")
        self.assertEqual(worker.tick().dex_quote.amount, 50 * 10**18)
        self.assertEqual(worker.dex.settings.interval, 12)

    def test_stale_and_inadequate_depth_skip_without_refresh(self):
        worker = self.worker(private_balances=True)
        book = self.rest.depth
        self.rest.depth = lambda: book() | {"asks": [["10", "10"]]}
        first, second = [value for _, value in worker.tick().directions]
        self.assertEqual(first.status, "partial")
        self.assertEqual(second.status, "unknown")
        self.now += 5
        self.rest.depth = lambda: book() | {"time": int(self.now * 1000) - 6000}
        self.assertEqual(worker.tick().directions[0][1].status, "unknown")
        self.assertEqual(self.relay.methods.count("eth_getBalance"), 1)

    def test_log_rotation_redaction_and_simulation_trade_file_empty(self):
        with TemporaryDirectory() as folder:
            logger, trades = worker_logging("METIS", folder, "DEBUG")
            self.addCleanup(lambda: [handler.close() for item in (logger, trades) for handler in item.logger.handlers])
            for handler in logger.logger.handlers:
                if type(handler) is logging.StreamHandler:
                    handler.setLevel(logging.CRITICAL)
            worker = self.worker(private_balances=True, logger=logger)
            self.market.available_snapshot = Mock(side_effect=Unavailable("synthetic-secret"))
            worker.tick()
            path = Path(folder) / "METIS"
            report = (path / "arbitrage_bot.log").read_text()
            self.assertIn("threshold=0.15", report)
            self.assertIn("partial_subtotal", report)
            self.assertIn("no trade", report)
            self.assertNotIn("synthetic-secret", report)
            self.assertEqual((path / "trades.log").read_text(), "")


    def test_held_funds_excluded_and_reserve_shortage_still_reports_profit(self):
        self.rest.rows[1].update({"available": "10", "holds": "99990", "balance": "100000"})
        observation = Mock()
        observation.nonce.return_value = 3
        observation.estimate.side_effect = self.fee
        worker = self.worker(fee_observation=observation, private_balances=True, verified_account_fees=True,
                             fee_policies=dict.fromkeys(("buy", "sell"), FeePolicy("quote")))
        result = worker.tick().directions[0][1]
        self.assertIsNotNone(result.profit)
        self.assertIn("KuCoin: insufficient METIS", " ".join(result.reasons))
        self.dex.settings = replace(self.dex.settings, reserve=D(200))
        result = worker.tick().directions[0][1]
        self.assertIn("NetSwap: insufficient METIS", " ".join(result.reasons))

    def test_kcs_requires_separate_funding_and_sell_remains_partial(self):
        policy = FeePolicy("KCS", D(".001"), D(10), self.now + 5)
        self.rest.rows[-1].update({"available": "0", "holds": "100", "balance": "100"})
        observation = Mock()
        observation.nonce.return_value = 3
        observation.estimate.side_effect = self.fee
        worker = self.worker(fee_observation=observation, private_balances=True, verified_account_fees=True,
                             fee_policies={"buy": policy, "sell": policy})
        first, second = [value for _, value in worker.tick().directions]
        self.assertEqual(first.status, "partial")
        self.assertIn("no enforceable upper bound", " ".join(first.reasons))
        self.assertIn("insufficient KCS", " ".join(second.reasons))
        self.assertIsNotNone(second.profit)

    def test_logs_per_worker_and_no_simulated_trade(self):
        with TemporaryDirectory() as directory:
            for name, chain in (("METIS", 1088), ("TEST", 123)):
                logger, trades = worker_logging(name, directory, level="DEBUG", chain_id=chain)
                self.addCleanup(lambda handlers: [handler.close() for handler in handlers],
                                logger.logger.handlers + trades.logger.handlers)
                if name == "METIS":
                    self.worker(logger=logger).tick()
                else:
                    logger.info("shared feed event")
                path = Path(directory, name)
                self.assertTrue((path / "errors.log").exists())
                self.assertEqual((path / "trades.log").read_bytes(), b"")
                self.assertIn(f"[{name}]", (path / "arbitrage_bot.log").read_text())
            self.assertEqual(set(item.name for item in Path(directory).iterdir()), {"TEST", "METIS"})


class LifecycleTest(unittest.TestCase):
    def test_cli_builds_metis_with_shared_client_and_feed(self):
        entered = Event()
        metis, market = Mock(symbol=METIS), Mock()

        def feed(stop, logger, *, symbols):
            self.assertEqual(symbols, (METIS,))
            entered.set()
            stop.wait(2)

        def run(stop):
            self.assertTrue(entered.wait(2))
            stop.set()

        metis.run.side_effect = run
        market.run.side_effect = feed
        with patch("sys.argv", ["main_bot", "--integrated", "--kucoin-balances"]), patch(
            "main_bot.load_dotenv"
        ), patch("main_bot.worker_logging", return_value=(Mock(), Mock())), patch(
            "main_bot._market", return_value=market
        ) as init, patch("main_bot._metis_worker"), patch(
            "main_bot.IntegratedMetisWorker", return_value=metis
        ) as metis_init, patch(
            "main_bot.signal.signal"
        ):
            self.assertEqual(_run_workers_cli(), 0)
        init.assert_called_once_with(True)
        self.assertIs(metis_init.call_args.args[2], market)
        market.run.assert_called_once()
        metis.logger.error.assert_not_called()

    def test_healthy_worker_survives_cycle_failure(self):
        failed, healthy = Mock(), Mock()
        crashed = Event()

        def crash(stop):
            crashed.set()
            raise RuntimeError("synthetic worker failure")

        def survive(stop):
            crashed.wait(2)
            stop.set()

        failed.run.side_effect, healthy.run.side_effect = crash, survive
        self.assertTrue(run_workers((failed, healthy), Event()))
        failed.logger.error.assert_called_once()
        healthy.run.assert_called_once()

    def test_manual_reload_applies_independently_at_cycle_boundaries(self):
        from dex.netswap.config import Settings

        busy, release = Event(), Event()

        class TestWorker(Worker):
            def _cycle(self):
                busy.set()
                release.wait(2)

        blocked = TestWorker(Mock(settings=Settings()), WALLET)
        other = Worker(Mock(settings=Settings()), WALLET)
        thread = Thread(target=blocked.tick, daemon=True)
        thread.start()
        try:
            self.assertTrue(busy.wait(2))
            blocked.request_reload({"amount": D(60)})
            other.request_reload({"amount": D(51)})
            other._apply_requested_reload()
            self.assertEqual(other.dex.settings.amount, D(51))
            self.assertEqual(blocked.dex.settings.amount, D(50))
            for bad in ({"rpc": "blocked"}, {"amount": D(-1)}, {"mode": "Normal"}):
                other.request_reload(bad)
                other._apply_requested_reload()
                self.assertEqual(other.dex.settings.amount, D(51))
        finally:
            release.set()
            thread.join(2)
        blocked._apply_requested_reload()
        self.assertEqual(blocked.dex.settings.amount, D(60))

    def test_sighup_is_the_common_manual_trigger_for_worker_settings(self):
        from dex.netswap.config import Settings

        with TemporaryDirectory() as directory:
            metis_path = Path(directory, "metis.json")
            metis_path.write_text("{}")
            metis = Worker(Mock(settings=Settings()), WALLET, logger=Mock())
            argv = ["main_bot", "--metis-settings", str(metis_path)]
            handlers = {}
            with patch("sys.argv", argv), patch("main_bot.load_dotenv"), patch(
                "main_bot.worker_logging", return_value=(Mock(), Mock())
            ), patch(
                "main_bot._metis_worker", return_value=metis
            ), patch("main_bot.signal.signal", side_effect=handlers.__setitem__), patch.object(
                metis, "request_reload", wraps=metis.request_reload
            ) as metis_request:
                metis_ready = Event()

                def queue(worker, ready, values):
                    Worker.request_reload(worker, values)
                    ready.set()

                metis_request.side_effect = lambda values: queue(metis, metis_ready, values)

                def run(active, stop, **options):
                    auxiliary = options["auxiliaries"]
                    for thread in auxiliary:
                        thread.start()
                    try:
                        metis_path.write_text('{"mode":"Normal"}')
                        metis_request.assert_not_called()
                        handlers[signal.SIGHUP]()
                        self.assertTrue(metis_ready.wait(2))
                        for worker in active:
                            worker._apply_requested_reload()
                    finally:
                        stop.set()
                        for event in options["wake_reload"]:
                            event.set()
                        for thread in auxiliary:
                            thread.join(2)
                    return all(not thread.is_alive() for thread in auxiliary)

                with patch("main_bot.run_workers", side_effect=run):
                    self.assertEqual(_run_workers_cli(), 0)
            self.assertEqual(metis.dex.settings.amount, D(50))
            metis.logger.error.assert_called_once()

    def test_bounded_shutdown_with_unresponsive_worker(self):
        stop, entered, release = Event(), Event(), Event()
        worker = Mock()

        def run(event):
            entered.set()
            event.set()
            release.wait(2)

        worker.run.side_effect = run
        try:
            self.assertFalse(run_workers((worker,), stop, shutdown_timeout=0.01))
            self.assertTrue(entered.is_set())
        finally:
            release.set()

    def test_normal_controls_rejected_and_runner_denies_sockets(self):
        from dex.netswap.config import Settings

        dex = Mock(settings=Settings())
        market = KuCoin(rest=Mock())
        workers = (Worker(dex, WALLET), MetisWorker(dex, WALLET),
                   IntegratedMetisWorker(dex, WALLET, market), QuoteWorker(market, METIS))
        for worker in workers:
            with self.subTest(worker=type(worker).__name__), self.assertRaises((ValueError, RpcError)):
                worker.control("RELOAD", {"mode": "Normal"})
        for create in (socket.socket, socket.socketpair):
            with self.assertRaises(OSError) as blocked:
                create()
            self.assertEqual(blocked.exception.errno, errno.EPERM)
