from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from decimal import Decimal as D
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Barrier, Event
import unittest
from unittest.mock import Mock, patch

from balance_manager import Requirement, Resource
from dex.netswap.execution import Journal
from dex.saucerswap.execution import TransactionJournal
from execution_journal import ExecutionJournal, execution_ownership
from execution_model import Actual, Plan, Policy, PreparedAction
from kucoin.orders import Orders
from trade_execution import Activation, ExecutionSession, TradeCoordinator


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
        self.quote_resource = Resource(name, "1", self.resource.network, "USDT" if name == "KuCoin" else "USDC")

    def plan(self, side, net):
        self.plans.append((side, net))
        rate = self.prices[side]
        identity = f"{self.name}-{self.base}-{len(self.plans)}"

        def send():
            self.sent.append((identity, side, net))
            self.events.append((self.name, side, net))
            self.on_send()

        def prepare():
            self.on_prepare()
            return PreparedAction(identity, {"side": side, "net": str(net)}, send)

        key, principal = (self.quote_resource, -rate * net) if side == "buy" else (self.resource, net)
        return Plan(self.operation, net, rate * net, (Requirement(key, principal, D(0), D(0)),),
                    self.clock() + 5 if self.current else self.clock(), lambda: self.current, prepare)

    def reconcile(self, identity, proof, timeout):
        self.events.append(("lookup", identity, timeout))
        if not self.results:
            return None
        status, volume, cash, fee = self.results.pop(0)
        volume = D(proof["net"]) if volume is None else D(volume)
        debits = ((self.quote_resource, -D(cash)),) if D(cash) < 0 else ((self.resource, volume),)
        return Actual(status, volume, D(cash), D(fee), debits, (("fee", D(fee)),), identity)


class TradeTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.paths = {name: Path(tmp.name) / name for name in ExecutionJournal.LEGACY}
        TransactionJournal(self.paths["saucerswap"])
        Journal(self.paths["netswap"])
        Orders(self.paths["kucoin"], Mock(), Mock())
        self.journal = ExecutionJournal(self.paths)
        self.now = 100
        self.clock = lambda: self.now
        self.activation = Activation(True, True, True, True, True, True)
        self.session = self.restart()
        self.events = []
        self.dex = Venue("SaucerSwap", "HBAR", self.events, self.clock)
        self.market = Venue("KuCoin", "HBAR", self.events, self.clock)
        self.policy = Policy(D(1), D(".15"), D(".15"), 3)
        self.available = Mock(side_effect=lambda keys: dict.fromkeys(keys, D(100000)))
        self.log = Mock()
        self.bot = self.coordinator()

    def restart(self):
        return ExecutionSession(ExecutionJournal(self.paths), lambda: True, lambda: self.activation,
                                lambda: True, clock=self.clock)

    def coordinator(self, worker="HBAR", dex=None, market=None):
        return TradeCoordinator(self.session, worker, dex or self.dex, market or self.market,
                                self.available, trades=self.log)

    def cycle(self, **kwargs):
        return self.bot.cycle(self.policy, **kwargs)

    def outcomes(self, *results):
        return [("success", None, cash, fee) for cash, fee in results]

    def test_all_directions_dex_first_and_actual_pnl(self):
        for venue, worker in (("SaucerSwap", "HBAR"), ("NetSwap", "METIS")):
            for side in ("buy", "sell"):
                with self.subTest(venue=venue, side=side):
                    dex = Venue(venue, worker, self.events, self.clock)
                    market = Venue("KuCoin", worker, self.events, self.clock)
                    if side == "sell":
                        dex.prices["buy"] = D("-103")
                    dex.results = self.outcomes(("-100" if side == "buy" else "101", ".1"))
                    market.results = self.outcomes(("101" if side == "buy" else "-100", ".2"))
                    # Each funded trade consumes its own actual resources.
                    # DEX fee valuation in this fixture is external to cash.
                    self.bot = self.coordinator(worker, dex, market)
                    self.assertEqual(self.cycle(), "PENDING")
                    trade = self.journal.trade(worker)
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
        self.assertIsNone(self.journal.trade("HBAR")["realized"])
        self.assertEqual(self.cycle(), "INCOMPLETE")

    def test_crash_after_persist_before_dispatch_never_sends_on_restart(self):
        original = self.journal.intent
        with patch.object(self.session.journal, "intent", side_effect=lambda *a: (
            original(*a), (_ for _ in ()).throw(Crash())
        )):
            with self.assertRaises(Crash):
                self.cycle()
        identity = self.journal.actions(self.journal.trade("HBAR")["id"])[0]["identity"]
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
        self.dex.on_prepare = lambda: setattr(self, "activation", Activation())
        self.assertEqual(self.cycle(), "PAUSED")
        self.assertFalse(self.dex.sent)
        self.assertEqual(self.cycle(draining=True, continue_trade=False), "ABORTED")
        self.activation = Activation(True, True, True, True, True, True)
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
        TransactionJournal(self.paths["saucerswap"]).begin("HBAR", "unlinked")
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

    def test_activation_settings_alone_do_not_grant_and_incomplete_schema_denies(self):
        self.activation = replace(self.activation, explicitly_authorized=False)
        self.assertIsNone(self.cycle())
        self.assertFalse(self.dex.sent)
        self.activation = replace(self.activation, explicitly_authorized=True)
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

    def test_host_lock_fences_second_owner_and_releases(self):
        with execution_ownership() as held:
            self.assertTrue(held())
            with self.assertRaises(BlockingIOError), execution_ownership():
                self.fail("competing ownership granted")
        self.assertFalse(held())
        with execution_ownership() as next_owner:
            self.assertTrue(next_owner())
