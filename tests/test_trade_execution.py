from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from decimal import Decimal as D
from pathlib import Path
from hashlib import sha256
import sqlite3
from tempfile import TemporaryDirectory
from threading import Barrier, Event
import unittest
from unittest.mock import Mock, patch

from balance_manager import Requirement, Resource
from dex.netswap.client import Intent
from dex.netswap.config import CHAIN_ID, ROUTER
from dex.netswap.execution import Fee, Journal, intent_hash
from rpc import RpcError
from execution_journal import execution_ownership
from dex.netswap.journal import NetSwapJournal
from execution_model import Actual, FeeValue, Plan, Policy, PreparedAction
from settlement_fixture import Ledger
from kucoin.orders import Orders
from trade_execution import ExecutionSession, TradeCoordinator


class Crash(BaseException):
    pass


class Venue:
    def __init__(self, name, base, events, clock):
        self.name, self.base, self.events, self.clock = name, base, events, clock
        self.resource = Resource(name, "1", name if name != "KuCoin" else "CLASSIC-SPOT", base)
        self.plans, self.sent, self.results = [], [], []
        self.operation = "fok" if name == "KuCoin" else "swap"
        self.prices = {"buy": D("-100"), "sell": D("101")}
        self.current = True
        self.on_prepare = lambda: None
        self.on_send = lambda: None
        self.ledger = None
        self.nonce = 0
        self.fee_quality = "exact"
        self.quote_resource = Resource(name, "1", self.resource.network, "USDT" if name == "KuCoin" else "USDC")

    def plan(self, side, net, *, previous=None):
        self.plans.append((side, net))
        rate = self.prices[side]
        identity = f"{self.name}-{self.base}-{len(self.plans)}"
        if self.base == "METIS" and self.name == "KuCoin":
            identity += f"-{len(self.events)}"

        proof = {"side": side, "net": str(net)}
        if self.name == "NetSwap":
            wallet = "0x" + "12" * 20
            draft = Intent(side.upper(), ROUTER, b"synthetic", 0, 1, 125)
            identity = "0x" + sha256(f"{identity}/{self.nonce}".encode()).hexdigest()
            proof.update(wallet=wallet, chain=CHAIN_ID, nonce=self.nonce, signed_hash=identity,
                         nonce_block="0x" + "ab" * 32, intent_hash=intent_hash(draft, wallet, self.nonce),
                         intent=vars(draft) | {"data": draft.data.hex()})

        def send():
            self.sent.append((identity, side, net))
            self.events.append((self.name, side, net))
            self.on_send()

        def prepare():
            self.on_prepare()
            return PreparedAction(identity, proof, send)

        key, principal = (self.quote_resource, -rate * net) if side == "buy" else (self.resource, net)
        return Plan(self.operation, net, rate * net,
                    (Requirement(key, principal, D(0), D(0)), Requirement(self.resource, D(0), D(".3"), D(0))),
                    self.clock() + 5 if self.current else self.clock(), lambda: self.current, prepare,
                    (self.resource, self.quote_resource))

    def reconcile(self, identity, proof, timeout):
        self.events.append(("lookup", identity, timeout))
        if not self.results:
            return None
        status, volume, cash, fee = self.results.pop(0)
        volume = D(proof["net"]) if volume is None else D(volume)
        cash, fee = D(cash), D(fee)
        buy = proof["side"] == "buy"
        debits = ((self.quote_resource, -cash),) if buy else ((self.resource, volume),)
        credits = ((self.resource, volume),) if buy else ((self.quote_resource, cash),)
        valuation = FeeValue(self.resource.asset, D(1), "fixture-conversion", 99, 105, self.fee_quality, True,
                             D(1) if self.fee_quality == "exact" else None)
        actual = Actual(status, volume, cash, fee, debits + ((self.resource, fee),),
                        ((self.resource.asset, fee),), identity, credits, valuation)
        self.ledger.apply(self.name, identity, actual)
        return actual


class TradeTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.paths = {name: Path(tmp.name) / name for name in NetSwapJournal.LEGACY}
        Journal(self.paths["netswap"])
        Orders(self.paths["kucoin"], Mock(), Mock())
        self.journal = NetSwapJournal(self.paths)
        self.now = 100
        self.clock = lambda: self.now
        self.mode = "Normal"
        self.session = self.restart()
        self.events = []
        self.dex = Venue("FixtureDex", "TEST", self.events, self.clock)
        self.market = Venue("KuCoin", "TEST", self.events, self.clock)
        self.policy = Policy(D(1), D(".15"), D(".15"), 3)
        self.available = Mock(side_effect=lambda keys: dict.fromkeys(keys, D(100000)))
        self.ledger = Ledger(self.clock, self.available)
        self.log = Mock()
        self.bot = self.coordinator()

    def restart(self):
        return ExecutionSession(NetSwapJournal(self.paths), lambda: True, lambda: self.mode, clock=self.clock)

    def coordinator(self, worker="TEST", dex=None, market=None):
        dex, market = dex or self.dex, market or self.market
        dex.ledger = market.ledger = self.ledger
        return TradeCoordinator(self.session, worker, dex, market, self.available,
                                trades=self.log, settlement=self.ledger)

    def cycle(self, **kwargs):
        return self.bot.cycle(self.policy, **kwargs)

    def outcomes(self, *results):
        return [("success", None, cash, fee) for cash, fee in results]

    def test_metis_never_replans_after_both_intents(self):
        for expired in (False, True):
            with self.subTest(expired=expired):
                dex = Venue("NetSwap", "METIS", self.events, self.clock)
                dex.nonce = int(expired)
                market = Venue("KuCoin", "METIS", self.events, self.clock)
                bot = self.coordinator("METIS", dex, market)
                dex.results = self.outcomes(("-100", ".1"))
                market.results = self.outcomes(("101", ".1"))
                self.assertEqual(bot.cycle(self.policy), "PENDING")
                if expired:
                    self.now += 6
                self.assertEqual(len(market.plans), 1)
                self.assertEqual(bot.cycle(self.policy), "COMPLETE")

    def _paired_case(self, dex_status, market_status, expected):
        dex = Venue("NetSwap", "METIS", self.events, self.clock)
        market = Venue("KuCoin", "METIS", self.events, self.clock)
        dex.ledger = market.ledger = self.ledger
        def bot():
            return TradeCoordinator(ExecutionSession(NetSwapJournal(self.paths), lambda: True, lambda: self.mode, clock=self.clock), "METIS", dex, market, self.available)
        worker = bot()
        self.assertEqual(worker.cycle(self.policy), "PENDING")
        dex.results = [(dex_status, 1 if dex_status == "success" else 0,
                        -100 if dex_status == "success" else 0, ".01")]
        self.assertFalse(market.sent)
        if dex_status == "failed":
            dex.nonce += 1
            dex.results *= 2
            self.assertEqual(worker.cycle(self.policy), "FAILED")
            self.assertEqual(len(dex.sent), 2)
            self.assertFalse(market.sent)
            self.assertFalse(worker.pending)
            return
        self.assertEqual(worker.cycle(self.policy), "UNKNOWN")
        self.assertTrue(worker.pending)
        market.results = [(market_status, 1 if market_status == "success" else 0,
                           101 if market_status == "success" else 0, 0)]
        self.assertEqual(bot().cycle(self.policy), expected)
        with sqlite3.connect(self.paths["kucoin"]) as db:
            pnl, = db.execute("SELECT realized FROM arb_trades").fetchone()
        self.assertEqual(pnl, "0.99" if expected == "COMPLETE" else None)
        self.assertFalse(worker.pending)
        self.assertEqual((len(dex.sent), len(market.sent)), (1, 1))

    def test_paired_refresh_only_after_confirmed_exposure(self):
        from dex.netswap.normal import NormalWorker
        from metis_service import ServiceSettings
        worker = NormalWorker.__new__(NormalWorker)
        worker.stop, worker.session = Event(), self.session
        route = Mock(pending=False)
        worker.routes = {"METIS": (route, ServiceSettings())}
        for outcome in ("FAILED", "PENDING", "UNKNOWN", "COMPLETE", "INCOMPLETE"):
            refresh = Mock()
            route.cycle.return_value = outcome
            self.assertEqual(worker.tick(refresh=refresh), outcome)
            self.assertEqual(refresh.call_count, int(outcome in {"COMPLETE", "INCOMPLETE", "UNKNOWN", "FAILED"}))

    def test_direct_metis_pipeline_with_mocked_transports(self):
        from dex.netswap.client import NetSwap
        from dex.netswap.execution import Receipt
        from execution_model import Status
        from dex.netswap.adapter import NetSwapExecution, MetisRecord
        from kucoin.client import KuCoin
        from kucoin.execution import KuCoinExecution
        from dex.netswap.normal import MetisPort
        from test_metis_dual_pair import DualRelay
        from test_kucoin import Rest, OrderPort
        from test_netswap import WALLET

        session = ExecutionSession(self.journal, lambda: True, lambda: self.mode, clock=self.clock)
        relay = DualRelay()
        dex = NetSwap(relay, None, clock=self.clock)
        port = MetisPort(dex, session.authorized, Mock())
        orders = OrderPort()
        orders.fee = "0.047"
        client = KuCoin(rest=Rest(self.clock), clock=self.clock, wall=self.clock)
        bot = TradeCoordinator(session, "METIS", NetSwapExecution(dex, WALLET, port, Mock(), None),
                               KuCoinExecution(client, orders, "1234", "METIS-USDT", None))
        policy = replace(self.policy, amount=D(50))
        from dex.netswap.normal import NormalWorker
        from metis_service import ServiceSettings
        worker = NormalWorker.__new__(NormalWorker)
        worker.stop, worker.session, worker.logger = Event(), session, Mock()
        worker.routes = {"METIS": (bot, ServiceSettings(amount=policy.amount, profit_threshold=D(100)))}
        self.assertIsNone(worker.tick())
        lines = [call.args[0] for call in worker.logger.info.call_args_list]
        self.assertEqual(lines[0], "Starting arbitrage check cycle")
        self.assertIn("Netswap Metis_m.USDT prices: Sell=0.79720258, Buy=0.80280864", lines)
        self.assertIn("KuCoin Metis/USDT prices: Sell=0.99000000, Buy=1.00000000", lines)
        self.assertEqual(lines[-1], "No Arbitrage")
        self.assertFalse(orders.sent)
        identity = "0x" + "ac" * 32
        quote = dex.quote()
        with patch("dex.netswap.adapter.sign_intent", return_value=(identity, b"fixture")), patch.object(
                port, "submit", side_effect=TimeoutError) as send:
            worker.routes = {"METIS": (bot, ServiceSettings(amount=policy.amount))}
            worker.logger.reset_mock()
            self.assertEqual(worker.tick(), "UNKNOWN")
            lines = [call.args[0] for call in worker.logger.info.call_args_list]
            self.assertIn("Eligible opportunity: Metis_m.USDT, Buy Netswap", lines)
            self.assertIn("Arbitrage check incomplete", lines)
            self.assertNotIn("No Arbitrage", lines)
            worker.logger.reset_mock()
            self.assertFalse(orders.sent)
            receipt = Receipt(identity, relay.confirmed, WALLET, ROUTER, Status.SUCCESS, True, 110)
            record = MetisRecord(receipt, quote.amount, quote.buy, 10, 100, True, "buy")
            with patch.object(port, "receipt", return_value=record):
                self.assertEqual(worker.tick(), "COMPLETE")
                worker.logger.info.assert_not_called()
            send.assert_called_once()
            self.assertEqual(len(orders.sent), 1)
            self.assertFalse(bot.pending)
            with sqlite3.connect(self.paths["kucoin"]) as db:
                realized, detail = db.execute("SELECT realized,disposition FROM arb_trades").fetchone()
            self.assertEqual(D(realized), D("9.81256799999999989"))
            self.assertIn("0.047", detail)
            self.assertIn("METIS", detail)

    def test_paired_success(self):
        self._paired_case("success", "success", "COMPLETE")

    def test_paired_dex_only(self):
        self._paired_case("success", "failed", "INCOMPLETE")

    def test_paired_exchange_only(self):
        self._paired_case("failed", "success", "FAILED")

    def test_paired_failed(self):
        self._paired_case("failed", "failed", "FAILED")

    @patch("connection_config.slot", return_value="primary")
    def test_normal_worker_routes_through_shared_journal_and_drains(self, _fixture_slot):
        from dex.netswap.normal import NormalWorker
        from metis_service import ServiceSettings
        from dex.netswap.config import M_USDT, Settings

        primary, secondary = (Venue("NetSwap", "METIS", self.events, self.clock) for _ in range(2))
        primary.prices["buy"] = D("-103")
        primary.prices["sell"] = D("98")
        secondary.results = self.outcomes(("-100", ".1"))
        market = Venue("KuCoin", "METIS", self.events, self.clock)
        market.results = self.outcomes(("101", ".1"))
        for venue in (primary, secondary, market):
            venue.ledger = self.ledger
            venue.available = lambda: dict.fromkeys((market.resource, market.quote_resource), D(100000))
        secondary.available = lambda: dict.fromkeys((secondary.resource, secondary.quote_resource), D(100000))
        site = Mock(settlement=self.ledger)
        base = Mock()
        base.dex.stable_token = M_USDT
        stop = Event()
        settings = ServiceSettings(amount=D(1), usdc=Settings(amount=D(1)), mode="Normal")
        with patch("dex.netswap.normal.ClassicOrderPort"), patch("dex.netswap.normal.KuCoinExecution", return_value=market), patch(
                "dex.netswap.normal.NetSwapExecution", side_effect=[primary, secondary]):
            worker = NormalWorker(base, Mock(), settings, self.session, site, Mock(), stop)
        self.assertEqual(worker.tick(), "PENDING")
        self.assertIsNotNone(self.journal.trade("METIS/m.USDC"))
        self.assertEqual((len(primary.sent), len(secondary.sent)), (0, 1))
        stop.set()
        self.assertEqual(worker.tick(draining=True), "INCOMPLETE")
        worker.tick(draining=True)
        self.assertFalse(self.journal.open())
        self.assertFalse(market.sent)
        worker.tick(draining=True)
        self.assertEqual(len(secondary.sent), 1)

    def test_all_directions_dex_first_and_actual_pnl(self):
        for venue, worker in (("FixtureDex", "TEST"), ("NetSwap", "METIS")):
            for side in ("buy", "sell"):
                with self.subTest(venue=venue, side=side):
                    dex = Venue(venue, worker, self.events, self.clock)
                    market = Venue("KuCoin", worker, self.events, self.clock)
                    if side == "sell":
                        dex.nonce = 1
                        dex.prices["buy"] = D("-103")
                    dex.results = self.outcomes(("-100" if side == "buy" else "101", ".1"))
                    market.results = self.outcomes(("101" if side == "buy" else "-100", ".2"))
                    # Each funded trade consumes its own actual resources.
                    # DEX fee valuation in this fixture is external to cash.
                    self.bot = self.coordinator(worker, dex, market)
                    self.assertEqual(self.cycle(), "PENDING")
                    trade = self.journal.trade(worker)
                    if worker == "TEST":
                        self.assertEqual(self.cycle(), "PENDING")
                    self.assertEqual(self.cycle(), "COMPLETE")
                    self.assertEqual(dex.sent[-1][1:], (side, D(1)))
                    self.assertEqual(market.sent[-1][1:], ("sell" if side == "buy" else "buy", D(1)))
                    with sqlite3.connect(self.paths["kucoin"]) as db:
                        self.assertEqual(db.execute("SELECT realized FROM arb_trades WHERE id=?", (trade["id"],)).fetchone(),
                                         ("0.7",))

    def test_strict_threshold_and_loss_equality_for_completion(self):
        self.market.prices["sell"] = D("100.15")
        self.market.prices["buy"] = D("-102")
        self.assertIsNone(self.cycle())
        self.assertFalse(self.dex.sent)
        self.market.prices["sell"] = D(101)
        self.dex.results = self.outcomes(("-100", ".05"))
        self.assertEqual(self.cycle(), "PENDING")
        self.market.prices["sell"] = D("99.899")
        self.assertEqual(self.cycle(), "LOSS_BOUND")
        self.market.prices["sell"] = D("99.90")
        self.assertEqual(self.cycle(), "PENDING")
        self.market.results = self.outcomes(("99.90", "0"))
        self.assertEqual(self.cycle(), "COMPLETE")

    def test_funded_buy_completion_can_use_frozen_loss_headroom(self):
        self.dex.prices["buy"] = D("-110")
        self.dex.results = self.outcomes(("101", ".01"))
        self.assertEqual(self.cycle(), "PENDING")
        self.market.prices["buy"] = D("-101.14")
        self.assertEqual(self.cycle(), "PENDING")

    def test_first_leg_definitive_failure_and_balance_refresh(self):
        self.assertEqual(self.cycle(), "PENDING")
        self.dex.results = [("failed", "0", "0", ".01")]
        self.available.side_effect = OSError
        self.assertEqual(self.cycle(), "BLOCKED")
        self.assertTrue(self.bot.pending)
        self.available.side_effect = lambda keys: dict.fromkeys(keys, D(100000))
        self.assertEqual(self.cycle(), "FIRST_FAILED")
        self.assertFalse(self.market.sent)
        self.assertFalse(self.bot.pending)
        with sqlite3.connect(self.paths["kucoin"]) as db:
            self.assertEqual(db.execute("SELECT realized FROM arb_trades").fetchone(), ("-0.01",))

    def test_prerequisite_failure_prevents_swap_and_second_leg(self):
        self.dex.operation = "approve"
        self.assertEqual(self.cycle(), "PENDING")
        self.dex.results = [("failed", "0", "0", ".01")]
        self.assertEqual(self.cycle(), "FIRST_FAILED")
        self.assertEqual(len(self.dex.sent), 1)
        self.assertFalse(self.market.sent)

    def test_known_partial_retries_only_residual_and_does_not_reverse(self):
        self.dex.results = self.outcomes(("-100", "0"))
        self.market.results = [("partial", ".4", "40.4", "0"), ("success", None, "60.6", "0")]
        self.assertEqual(self.cycle(), "PENDING")
        self.assertEqual(self.cycle(), "PENDING")
        self.assertEqual(self.cycle(), "PENDING")
        self.assertEqual(self.market.sent[-1][2], D(".6"))
        self.assertEqual(self.cycle(), "COMPLETE")
        self.assertEqual(len(self.dex.sent), 1)

    def test_timeout_unknown_same_identity_then_retry_limit(self):
        self.dex.results = self.outcomes(("-100", "0"))
        self.assertEqual(self.cycle(), "PENDING")
        self.assertEqual(self.cycle(), "PENDING")
        self.assertEqual(self.cycle(), "UNKNOWN")
        self.assertEqual(self.cycle(), "UNKNOWN")
        self.assertEqual(len(self.market.sent), 1)
        self.assertEqual(self.events[-1], ("lookup", self.market.sent[0][0], 30))
        self.market.results = [("failed", "0", "0", "0")] * 4
        for index in range(4):
            self.assertEqual(self.cycle(), "PENDING" if index < 3 else "INCOMPLETE")
        self.assertEqual(len(self.market.sent), 4)
        self.assertEqual(len({row[0] for row in self.market.sent}), 4)
        self.assertIsNone(self.journal.trade("TEST")["realized"])
        self.assertEqual(self.cycle(), "INCOMPLETE")

    def test_crash_after_persist_before_dispatch_never_sends_on_restart(self):
        original = self.journal.intent
        with patch.object(self.session.journal, "intent", side_effect=lambda *a: (
            original(*a), (_ for _ in ()).throw(Crash())
        )):
            with self.assertRaises(Crash):
                self.cycle()
        identity = self.journal.actions(self.journal.trade("TEST")["id"])[0]["identity"]
        self.session = self.restart()
        self.bot = self.coordinator()
        self.assertFalse(self.session.can_admit())
        self.assertEqual(self.cycle(), "UNKNOWN")
        self.assertEqual(self.events[-1], ("lookup", identity, 30))
        self.assertFalse(self.dex.sent)

    def test_crash_after_send_and_between_legs_requires_recovery(self):
        self.dex.on_send = Mock(side_effect=Crash)
        with self.assertRaises(Crash):
            self.cycle()
        self.dex.results = self.outcomes(("-100", "0"))
        self.session = self.restart()
        self.bot = self.coordinator()
        self.assertEqual(self.cycle(), "INCOMPLETE")
        self.assertEqual(len(self.dex.sent), 1)
        self.assertFalse(self.market.sent)

    def test_crash_after_both_receipts_finalizes_without_sending_again(self):
        self.dex.results = self.outcomes(("-100", "0"))
        self.market.results = self.outcomes(("101", "0"))
        self.assertEqual(self.cycle(), "PENDING")
        self.assertEqual(self.cycle(), "PENDING")
        with patch.object(self.session.journal, "finish", side_effect=Crash):
            with self.assertRaises(Crash):
                self.cycle()
        self.session = self.restart()
        self.bot = self.coordinator()
        self.assertEqual(self.cycle(), "COMPLETE")
        self.assertEqual(len(self.market.sent), 1)

    def test_revocation_after_prepare_and_stop_keep_gate_closed(self):
        self.dex.on_prepare = lambda: setattr(self, "mode", "Dry-Run")
        self.assertEqual(self.cycle(), "PAUSED")
        self.assertFalse(self.dex.sent)
        self.assertEqual(self.cycle(draining=True, continue_trade=False), "ABORTED")
        self.mode = "Normal"
        stop = Event()
        self.bot.stop_requested = stop.is_set
        self.dex.on_prepare = stop.set
        self.assertEqual(self.cycle(), "PAUSED")
        self.assertFalse(self.dex.sent)

    def test_stop_drains_an_existing_dex_fill_under_frozen_settings(self):
        self.dex.results = self.outcomes(("-100", "0"))
        self.market.results = self.outcomes(("101", "0"))
        self.assertEqual(self.cycle(), "PENDING")
        self.bot.stop_requested = lambda: True
        self.assertEqual(self.cycle(draining=True), "PENDING")
        self.assertEqual(self.cycle(draining=True), "COMPLETE")
        self.assertIsNone(self.cycle())
        self.assertEqual((len(self.dex.sent), len(self.market.sent)), (1, 1))

    def test_crash_between_committed_dex_receipt_and_market_preparation(self):
        self.dex.results = self.outcomes(("-100", "0"))
        self.assertEqual(self.cycle(), "PENDING")
        with patch.object(self.market, "plan", side_effect=Crash):
            with self.assertRaises(Crash):
                self.cycle()
        self.session = self.restart()
        self.bot = self.coordinator()
        self.assertEqual(self.cycle(), "INCOMPLETE")
        self.assertEqual(len(self.dex.sent), 1)
        self.assertFalse(self.market.sent)

    def test_reload_request_during_first_preparation_prevents_dispatch(self):
        reload = Event()
        self.bot.reload_requested = reload.is_set
        self.dex.on_prepare = reload.set
        self.assertEqual(self.cycle(), "PAUSED")
        self.assertFalse(self.dex.sent)
        self.assertEqual(self.cycle(), "ABORTED")

    def test_stale_plan_and_missing_balance_do_not_dispatch(self):
        self.dex.current = False
        self.assertIsNone(self.cycle())
        self.dex.current = True
        self.available.side_effect = None
        self.available.return_value = {}
        self.assertIsNone(self.cycle())
        self.assertFalse(self.dex.sent)

    def test_uncertain_shared_asset_blocks_only_affected_peer(self):
        self.dex.prices["buy"] = D("-103")
        self.assertEqual(self.cycle(), "PENDING")  # KuCoin USDT is reserved by the opposite buy.
        dex = Venue("NetSwap", "METIS", self.events, self.clock)
        dex.prices["buy"] = D("-103")
        market = Venue("KuCoin", "METIS", self.events, self.clock)
        peer = self.coordinator("METIS", dex, market)
        self.assertIsNone(peer.cycle(self.policy))
        dex.prices["buy"] = D("-100")
        self.assertEqual(peer.cycle(self.policy), "PENDING")  # Shared quote asset is untouched.
        self.assertEqual(self.cycle(), "UNKNOWN")

    def test_unlinked_legacy_corrupt_and_absent_journals_fail_closed(self):
        with self.assertRaises(ValueError):
            NetSwapJournal(self.paths | {"retired": self.paths["kucoin"]}, read_only=True)
        with sqlite3.connect(self.paths["netswap"]) as db:
            db.execute("INSERT INTO netswap(hash,wallet,nonce,intent,state) VALUES ('id','wallet','1','{}','UNKNOWN')")
        self.assertFalse(self.session.can_admit())
        self.paths["netswap"].write_bytes(b"corrupt")
        with self.assertRaises(sqlite3.DatabaseError):
            self.restart()
        self.paths["netswap"].unlink()
        with self.assertRaises(FileNotFoundError):
            self.restart()

    def test_parallel_disjoint_workers_can_both_reserve_and_send(self):
        gate = Barrier(2)

        def concurrent_read(keys):
            gate.wait(2)
            return dict.fromkeys(keys, D(100000))

        self.available.side_effect = concurrent_read
        peer_dex = Venue("NetSwap", "METIS", self.events, self.clock)
        peer_market = Venue("KuCoin", "METIS", self.events, self.clock)
        peer = self.coordinator("METIS", peer_dex, peer_market)
        with ThreadPoolExecutor(2) as pool:
            first, second = pool.submit(self.cycle), pool.submit(peer.cycle, self.policy)
            self.assertEqual((first.result(3), second.result(3)), ("PENDING", "PENDING"))
        self.assertEqual((len(self.dex.sent), len(peer_dex.sent)), (1, 1))

    def test_crash_after_trade_record_before_first_intent_aborts_without_dispatch(self):
        with patch.object(self.session.journal, "intent", side_effect=Crash):
            with self.assertRaises(Crash):
                self.cycle()
        self.session = self.restart()
        self.bot = self.coordinator()
        self.assertEqual(self.cycle(), "ABORTED")
        self.assertFalse(self.dex.sent)
        self.assertFalse(self.market.sent)

    def test_crash_after_second_leg_intent_preserves_exact_client_identity(self):
        self.dex.results = self.outcomes(("-100", "0"))
        self.assertEqual(self.cycle(), "PENDING")
        self.market.on_send = Mock(side_effect=Crash)
        with self.assertRaises(Crash):
            self.cycle()
        self.session = self.restart()
        self.bot = self.coordinator()
        self.assertEqual(self.cycle(), "UNKNOWN")
        self.assertEqual(self.events[-1], ("lookup", self.market.sent[0][0], 30))
        self.market.results = self.outcomes(("101", "0"))
        self.assertEqual(self.cycle(), "COMPLETE")
        self.assertEqual(len(self.market.sent), 1)

    def test_cross_trade_duplicate_identity_stays_blocked(self):
        self.dex.results = self.outcomes(("-100", "0"))
        self.market.results = self.outcomes(("101", "0"))
        self.assertEqual(self.cycle(), "PENDING")
        self.assertEqual(self.cycle(), "PENDING")
        self.assertEqual(self.cycle(), "COMPLETE")
        self.dex.plans.clear()
        self.assertEqual(self.cycle(), "BLOCKED")
        self.assertEqual(len(self.dex.sent), 1)

    def test_dry_run_denies_dispatch_and_incomplete_schema_denies(self):
        self.mode = "Dry-Run"
        self.assertIsNone(self.cycle())
        self.assertFalse(self.dex.sent)
        self.mode = "Normal"
        with sqlite3.connect(self.paths["netswap"]) as db:
            db.execute("DROP TABLE netswap")
            db.execute("CREATE TABLE netswap (hash TEXT)")
        self.assertFalse(self.session.can_admit())

    def test_scoped_balance_publish_ignores_disjoint_but_rejects_invalidated_keys(self):
        manager = self.session.balances
        first, second = self.dex.resource, self.market.resource
        a, b = manager.begin_refresh([first]), manager.begin_refresh([second])
        manager.invalidate([first])
        self.assertFalse(manager.publish(a, {first: D(10)}, self.now + 5))
        self.assertTrue(manager.publish(b, {second: D(10)}, self.now + 5))
        self.assertFalse(manager.publish(b, {second: D(100)}, self.now + 5))

    def ready_to_finish(self):
        self.dex.results = self.outcomes(("-100", ".01"))
        self.market.results = self.outcomes(("101", ".02"))
        self.assertEqual(self.cycle(), "PENDING")
        self.assertEqual(self.cycle(), "PENDING")
        return self.journal.trade("TEST")["id"]

    def assert_unsettled(self, identity):
        row = self.journal.trade("TEST")
        self.assertEqual(row["id"], identity)
        self.assertIsNone(row["realized"])
        self.assertIsNone(row["disposition"])
        self.assertIn(self.market.quote_resource, self.journal.uncertain_resources("peer"))
        self.assertFalse(self.session.balances.cancel(identity, "TEST"))

    def test_inconsistent_fresh_post_balances_do_not_release(self):
        identity = self.ready_to_finish()
        original = self.ledger.attribute

        def mismatched(*args):
            result = original(*args)
            positions = result.after.positions.copy()
            p = positions[self.market.quote_resource]
            positions[self.market.quote_resource] = replace(p, available=p.available + D(1))
            return replace(result, after=replace(result.after, positions=positions))

        with patch.object(self.ledger, "attribute", side_effect=mismatched):
            self.assertEqual(self.cycle(), "BLOCKED")
            self.assert_unsettled(identity)
        self.assertEqual(self.cycle(), "COMPLETE")

    def test_authoritative_balances_without_action_attribution_stay_quarantined_after_restart(self):
        identity = self.ready_to_finish()
        original = self.ledger.attribute

        def unattributed(*args):
            result = original(*args)
            return replace(result, movements=tuple(replace(item, action=None) for item in result.movements))

        with patch.object(self.ledger, "attribute", side_effect=unattributed):
            self.assertEqual(self.cycle(), "BLOCKED")
            self.assert_unsettled(identity)
            self.session = self.restart()
            self.bot = self.coordinator()
            self.assertFalse(self.session.can_admit())
            self.assertEqual(self.cycle(), "BLOCKED")
            self.assert_unsettled(identity)
        self.assertEqual(self.cycle(), "COMPLETE")
        self.assertEqual(len(self.market.sent), 1)

    def test_external_cash_and_hold_changes_are_attributed_without_inflating_pnl(self):
        identity = self.ready_to_finish()
        self.ledger.move(self.market.quote_resource, D(50), reference="separate-cooperating-trade")
        self.ledger.move(self.market.quote_resource, D(-5), D(5), reference="external-hold")
        self.assertEqual(self.cycle(), "COMPLETE")
        with sqlite3.connect(self.paths["kucoin"]) as db:
            pnl, proof = db.execute("SELECT realized, disposition FROM arb_trades WHERE id=?", (identity,)).fetchone()
        self.assertEqual(pnl, "0.97")
        self.assertIn("separate-cooperating-trade", proof)
        self.assertIn("external-hold", proof)

    def test_stale_or_incomplete_attribution_never_releases(self):
        identity = self.ready_to_finish()
        original = self.ledger.attribute
        for transform in (lambda result: replace(result, complete=False),
                          lambda result: replace(result, after=replace(result.after, expires=self.now)),
                          lambda result: replace(result, movements=result.movements[:-1])):
            with patch.object(self.ledger, "attribute", side_effect=lambda *args: transform(original(*args))):
                self.assertEqual(self.cycle(), "BLOCKED")
                self.assert_unsettled(identity)

    def test_crash_after_durable_attribution_before_release_preserves_safe_restart(self):
        identity = self.ready_to_finish()
        manager = self.session.balances
        credit = self.market.quote_resource
        ticket = manager.begin_refresh([credit])
        with patch.object(manager, "settle", side_effect=Crash):
            with self.assertRaises(Crash):
                self.cycle()
        self.assertFalse(manager.publish(ticket, {credit: D(100000)}, self.now + 5))
        with sqlite3.connect(self.paths["kucoin"]) as db:
            status, proof = db.execute("SELECT state, disposition FROM arb_trades WHERE id=?", (identity,)).fetchone()
        self.assertEqual(status, "COMPLETE")
        self.assertTrue(proof)
        self.session = self.restart()
        self.bot = self.coordinator()
        self.assertFalse(self.bot.pending)
        self.assertTrue(self.session.can_admit())

    def test_bounded_native_value_settles_balances_without_exact_realized_pnl(self):
        self.dex.fee_quality = "bounded"
        identity = self.ready_to_finish()
        self.assertEqual(self.cycle(), "COMPLETE")
        with sqlite3.connect(self.paths["kucoin"]) as db:
            pnl, proof = db.execute("SELECT realized, disposition FROM arb_trades WHERE id=?", (identity,)).fetchone()
        self.assertIsNone(pnl)
        self.assertIn('"actual_cash": "1"', proof)
        self.assertIn('"pnl_quality": "bounded"', proof)
        self.assertIn('"bounded_pnl": "0.97"', proof)
        row = self.journal.actions(identity)[0]["actual"]
        self.assertIn('"source": "fixture-conversion"', row)
        self.assertIn('"quality": "bounded"', row)

    def test_distinct_metis_hash_cannot_reuse_pending_or_terminal_nonce_across_writers(self):
        dex = Venue("NetSwap", "METIS", self.events, self.clock)
        market = Venue("KuCoin", "METIS", self.events, self.clock)
        dex.results = self.outcomes(("-100", "0"))
        market.results = self.outcomes(("101", "0"))
        self.bot = self.coordinator("METIS", dex, market)
        self.assertEqual(self.cycle(), "PENDING")
        legacy = Journal(self.paths["netswap"])
        wallet = "0x" + "12" * 20
        draft = Intent("BUY", ROUTER, b"new data", 0, 1, 125)
        digest = intent_hash(draft, wallet, 0)
        fee = Fee(21000, 1, 0, 0, digest, "0x" + "ab" * 32)
        other_id = "0x" + "cd" * 32
        with self.assertRaises(RpcError):
            legacy.begin(other_id, wallet, 0, draft, fee)
        self.assertEqual(self.cycle(), "COMPLETE")
        self.session = self.restart()
        self.bot = self.coordinator("METIS", dex, market)
        with self.assertRaises(RpcError):
            legacy.begin(other_id, wallet, 0, draft, fee)
        self.assertEqual(self.cycle(), "BLOCKED")
        self.assertEqual(len(dex.sent), 1)
        self.assertEqual(self.cycle(), "ABORTED")
        dex.nonce = 1
        self.assertEqual(self.cycle(), "PENDING")
        self.assertEqual(len(dex.sent), 2)

    def test_metis_claim_and_cross_venue_intent_rollback_together(self):
        dex = Venue("NetSwap", "METIS", self.events, self.clock)
        market = Venue("KuCoin", "METIS", self.events, self.clock)
        self.bot = self.coordinator("METIS", dex, market)
        with sqlite3.connect(self.paths["kucoin"]) as db:
            db.execute("""CREATE TRIGGER fixture_abort BEFORE INSERT ON arb_actions
                          BEGIN SELECT RAISE(ABORT, 'fixture journal failure'); END""")
        self.assertEqual(self.cycle(), "BLOCKED")
        with sqlite3.connect(self.paths["netswap"]) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM netswap").fetchone(), (0,))
        self.assertFalse(dex.sent)

    def test_action_hold_requires_explicit_release_despite_matching_total(self):
        identity = self.ready_to_finish()
        action = self.market.sent[0][0]
        self.ledger.move(self.market.quote_resource, D(-4), D(4), action=("KuCoin", action), reference=action)
        self.assertEqual(self.cycle(), "BLOCKED")
        self.assert_unsettled(identity)
        self.ledger.move(self.market.quote_resource, D(4), D(-4), action=("KuCoin", action), reference=action)
        self.assertEqual(self.cycle(), "COMPLETE")

    def test_failed_prerequisite_without_attribution_keeps_hold_and_no_realized_loss(self):
        self.dex.operation = "approve"
        self.dex.results = [("failed", "0", "0", ".01")]
        self.assertEqual(self.cycle(), "PENDING")
        identity = self.journal.trade("TEST")["id"]
        with patch.object(self.ledger, "attribute", return_value=None):
            self.assertEqual(self.cycle(), "BLOCKED")
            self.assert_unsettled(identity)
        self.assertFalse(self.market.sent)
        self.assertEqual(self.cycle(), "FIRST_FAILED")

    def test_parallel_trades_reconcile_shared_usdt_credits_independently(self):
        self.dex.results = self.outcomes(("-100", "0"))
        self.market.results = self.outcomes(("101", "0"))
        dex = Venue("NetSwap", "METIS", self.events, self.clock)
        market = Venue("KuCoin", "METIS", self.events, self.clock)
        dex.results = self.outcomes(("-100", "0"))
        market.results = self.outcomes(("101", "0"))
        peer = self.coordinator("METIS", dex, market)
        self.assertEqual(self.market.quote_resource, market.quote_resource)
        self.assertEqual(self.cycle(), "PENDING")
        self.assertEqual(peer.cycle(self.policy), "PENDING")
        self.assertEqual(self.cycle(), "PENDING")
        self.assertEqual(self.cycle(), "COMPLETE")
        self.assertEqual(peer.cycle(self.policy), "COMPLETE")
        with sqlite3.connect(self.paths["kucoin"]) as db:
            self.assertEqual(db.execute("SELECT realized FROM arb_trades ORDER BY worker").fetchall(), [("1",), ("1",)])

    def test_host_lock_fences_second_owner_and_releases(self):
        from lock_fixture import isolated_lock
        with isolated_lock(self.paths["kucoin"].parent):
            self._check_execution_lock()

    def _check_execution_lock(self):
        with execution_ownership() as held:
            self.assertTrue(held())
            with self.assertRaises(BlockingIOError), execution_ownership():
                self.fail("competing ownership granted")
        self.assertFalse(held())
        with execution_ownership() as next_owner:
            self.assertTrue(next_owner())
