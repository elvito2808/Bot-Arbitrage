"""Owner scenarios with no network or private input."""
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Lock
import unittest
from unittest.mock import Mock, call, patch

from eth_account import Account
from dex.netswap.adapter import NetSwapExecution
from dex.netswap.cli import edit
from dex.netswap.client import NetSwap, calldata, contract
from dex.netswap.config import M_USDC, M_USDT, METIS, ROUTER
from dex.netswap.normal import MetisPort
from dex.netswap.service import BalanceTimer, config, initialize, monitor_liquidity
from rpc import RpcError, TransportError
from test_metis_dual_pair import DualRelay
from test_netswap import WALLET, KEY
import test_trade_execution as harness


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.now = 100
        self.relay = DualRelay()
        self.relay.reserves = self.relay.reserves.copy()
        self.routes = [NetSwap(self.relay, None, stable_token=t, clock=lambda: self.now,
                               wall_clock=lambda: self.now) for t in (M_USDT, M_USDC)]
        self.first, self.second = self.routes
        self.stop = Event()
        self.log = Mock()

    def test_unlimited_backoff_then_connect_and_stop(self):
        with patch.object(self.first, "connect", side_effect=[TransportError()] * 12 + [None]), patch.object(
                self.stop, "wait") as wait:
            self.assertTrue(initialize(self.routes, self.stop, self.log))
            self.assertEqual(wait.call_args_list, [call(i) for i in [1, 2, 4, 8, 16, 32] + [60] * 6])
        with patch.object(self.first, "connect", side_effect=TransportError()), patch.object(
                self.stop, "wait", side_effect=lambda delay: self.stop.set()), patch.object(self.first, "validate") as check:
            self.assertFalse(initialize(self.routes, self.stop, self.log))
            check.assert_not_called()

    def test_invalid_is_never_reactivated_by_reserves(self):
        self.relay.failing = RpcError("bad metadata")
        self.assertTrue(initialize(self.routes, self.stop, self.log))
        self.assertTrue(self.first.liquid)
        self.relay.failing = None
        self.assertFalse(self.second.liquidity())
        with self.assertRaises(RpcError):
            self.second.quote()
        self.relay.code = "0x"
        self.assertFalse(initialize(self.routes, self.stop, self.log))
        self.assertTrue(all(route.invalid for route in self.routes))

    def test_six_cycles_independent_cache_and_reactivation(self):
        self.assertTrue(initialize(self.routes, self.stop, self.log))
        original = self.second.quote()
        self.first.quote()
        self.relay.failing = TransportError("reserve timeout")
        for self.now in (105, 109.999):
            self.assertIs(self.second.quote(), original)
            self.assertEqual(original.expires, 110)
            self.assertEqual(self.first.quote().received, self.now)
        self.now = 110
        with self.assertRaises(TransportError):
            self.second.quote()
        self.assertEqual(self.first.cached.expires, 119.999)
        self.relay.failing = None
        self.now = 111
        self.assertEqual(self.second.quote().received, 111)
        self.relay.reserves[M_USDC] = 0
        self.now = 112
        with self.assertRaises(RpcError):
            self.second.quote()
        self.assertIsNone(self.second.cached)
        self.assertEqual(self.first.quote().received, 112)
        self.relay.reserves[M_USDC] = 60_000 * 10**6
        self.now = 412
        with patch.object(self.stop, "wait", side_effect=[False, True]) as wait:
            monitor_liquidity(lambda: self.routes, self.stop, 300, self.log, Lock())
            self.assertEqual(wait.call_args_list, [call(300), call(300)])
        self.assertEqual(self.second.quote().received, 412)

    def test_warm_rpc_and_source_math(self):
        initialize(self.routes, self.stop, self.log)
        spy = Mock(side_effect=self.relay)
        frame = {}
        for dex in self.routes:
            dex.rpc = spy
            self.relay.fee = 7
            q = dex.quote(frame)
            self.assertEqual(q.buy, q.stable_reserve * q.amount * 1000 //
                             ((q.native_reserve - q.amount) * 993) + 1)
            self.assertEqual(q.sell, q.amount * 993 * q.stable_reserve //
                             (q.native_reserve * 1000 + q.amount * 993))
        self.assertEqual(spy.call_count, 5)
        self.assertEqual([x.args[1]["data"] for x in spy.call_args_list if x.args[0] == "eth_call"],
                         ["0x" + calldata(method).hex() for method in ("getReserves", "feeRate", "getReserves")])

    def test_cli_shared_and_atomic(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "service.json"
            path.write_text('{"mode":"Dry-Run","usdc":{"amount":"12"}}')
            for field, value in dict(quote_validity=11, liquidity_interval=301, gas_multiplier=3,
                                     max_attempts=1, receipt_timeout=40, balance_interval=90).items():
                edit(path, field, str(value))
                settings, _ = config(path)
                self.assertEqual(getattr(settings, field), value)
                self.assertEqual(getattr(settings.usdc, field), value)
                self.assertEqual(settings.usdc.amount, 12)
                before = path.read_bytes()
                with self.assertRaises(ValueError):
                    edit(path, field, "0")
                self.assertEqual(path.read_bytes(), before)
            with self.assertRaises(ValueError):
                edit(path, "max_attempts", "3")

    def test_balance_error_retries_periodic_and_requested_refresh(self):
        timer = BalanceTimer(lambda: self.now)
        read = Mock(side_effect=[RpcError(), None, None])
        def advance(delay):
            if read.call_count == 1:
                self.assertFalse(timer.ready())
            elif read.call_count == 2:
                self.assertTrue(timer.ready())
                timer.request()
                self.assertFalse(timer.ready())
            else:
                self.stop.set()
            self.now += delay
        with patch.object(timer.wake, "wait", side_effect=advance) as wait:
            timer.run(self.stop, read, 1800, 5, self.log, "balances")
            self.assertEqual(wait.call_args_list, [call(5), call(1800), call(1800)])

    def test_signed_web3_buy_sell_and_final_gas_cap(self):
        for dex in self.routes:
            port = MetisPort(dex, lambda: False, Mock())
            adapter = NetSwapExecution(dex, WALLET, port, lambda: KEY, None)
            for side in ("buy", "sell"):
                action = adapter.plan(side, Decimal(50)).prepare()
                proof = action.proof
                self.assertEqual(proof["l2_max"], 100000 * 2 * 10**9)
                intent = proof["intent"]
                self.assertEqual(intent["deadline"], 130)
                self.assertEqual(intent["value"], 0 if side == "buy" else 50 * 10**18)
                fn, args = contract("router", ROUTER).decode_function_input("0x" + intent["data"])
                self.assertEqual(fn.fn_name, "swapTokensForExactMetis" if side == "buy" else "swapExactMetisForTokens")
                path = [dex.stable_token, METIS]
                self.assertEqual([v.lower() for v in args["path"]], path if side == "buy" else path[::-1])
                self.assertEqual(args["to"].lower(), Account.from_key(KEY).address.lower())
            dex.settings = replace(dex.settings, fee_cap=Decimal(".00015"))
            with self.assertRaisesRegex(RpcError, "exceeds cap"):
                adapter.plan("sell", Decimal(50))


class RetryTests(unittest.TestCase):
    def setUp(self):
        case = harness.TradeTest()
        case.setUp()
        self.addCleanup(case.doCleanups)
        self.case = case
        self.dex, self.market = (harness.Venue(n, "METIS", case.events, case.clock)
                                 for n in ("NetSwap", "KuCoin"))
        self.bot = case.coordinator("METIS", self.dex, self.market)
        self.market.results = case.outcomes(("101", ".1"))

    def begin(self):
        self.assertEqual(self.bot.cycle(self.case.policy), "PENDING")
        self.assertFalse(self.market.sent)
        self.dex.nonce = 1

    def test_revert_then_success(self):
        self.begin()
        self.dex.results = [("failed", 0, "0", ".1"), ("success", 1, "-100", ".1")]
        self.assertEqual(self.bot.cycle(self.case.policy), "COMPLETE")
        self.assertEqual([e[0] for e in self.case.events],
                         ["NetSwap", "lookup", "NetSwap", "lookup", "KuCoin", "lookup"])

    def test_timeout_second_success_late_first_success_no_third_send(self):
        self.begin()
        read = self.dex.reconcile
        self.dex.results = self.case.outcomes(("-100", ".1"), ("-100", ".1"))
        with patch.object(self.dex, "reconcile", side_effect=lambda *a: None if len(self.dex.sent) == 1 else read(*a)):
            self.assertEqual(self.bot.cycle(self.case.policy), "UNKNOWN")
        self.assertEqual(len(self.market.sent), 1)
        self.assertEqual(self.bot.cycle(self.case.policy), "INCOMPLETE")
        self.assertEqual((len(self.dex.sent), len(self.market.sent)), (2, 1))
        self.assertFalse(self.bot.pending)

    def test_delayed_success_after_both_unresolved_sends_one_order(self):
        self.begin()
        with patch.object(self.dex, "reconcile", return_value=None):
            self.assertEqual(self.bot.cycle(self.case.policy), "UNKNOWN")
        self.assertEqual(len(self.dex.sent), 2)
        self.assertFalse(self.market.sent)
        self.dex.results = [("failed", 0, "0", ".1"), ("success", 1, "-100", ".1")]
        self.assertEqual(self.bot.cycle(self.case.policy), "COMPLETE")
        self.assertEqual((len(self.dex.sent), len(self.market.sent)), (2, 1))

    def test_delayed_success_after_retry_preflight_failure(self):
        self.begin()
        with patch.object(self.dex, "reconcile", return_value=None), patch.object(
                self.dex, "plan", side_effect=RpcError("retry preflight failed")):
            self.assertEqual(self.bot.cycle(self.case.policy), "UNKNOWN")
        self.assertFalse(self.market.sent)
        self.dex.results = self.case.outcomes(("-100", ".1"))
        self.assertEqual(self.bot.cycle(self.case.policy), "COMPLETE")
        self.assertEqual((len(self.dex.sent), len(self.market.sent)), (1, 1))

    def test_both_timeouts_recovery_never_sends(self):
        self.begin()
        for _ in range(3):
            self.assertEqual(self.bot.cycle(self.case.policy), "UNKNOWN")
        self.assertEqual(len(self.dex.sent), 2)
        self.assertFalse(self.market.sent)

    def test_expired_same_nonce_fresh_deadline_and_one_finalized_hash(self):
        self.begin()
        self.dex.nonce = 0
        read = self.dex.reconcile
        self.dex.results = self.case.outcomes(("-100", ".1"))
        with patch.object(self.dex, "reconcile", side_effect=lambda *a: None if len(self.dex.sent) == 1 else read(*a)):
            self.assertEqual(self.bot.cycle(self.case.policy), "COMPLETE")
        self.assertNotEqual(self.dex.sent[0][0], self.dex.sent[1][0])
        self.assertEqual(len(self.market.sent), 1)
        self.assertTrue(self.case.restart().authorized())

    def test_one_attempt_config_stops_at_revert(self):
        self.case.policy = replace(self.case.policy, settings=(("max_attempts", "1"),))
        self.begin()
        self.dex.results = [("failed", 0, "0", ".1")]
        self.assertEqual(self.bot.cycle(self.case.policy), "FAILED")
        self.assertEqual(len(self.dex.sent), 1)
        self.assertFalse(self.market.sent)

    def test_normal_gas_both_attempts_and_retry_fee_in_profit(self):
        from dex.netswap.adapter import MetisRecord
        from dex.netswap.execution import Receipt, sign_intent
        from execution_model import Status
        from kucoin.client import KuCoin
        from kucoin.execution import KuCoinExecution
        from test_kucoin import Rest, OrderPort
        from trade_execution import TradeCoordinator
        import sqlite3

        case = self.case
        relay = DualRelay()
        dex = NetSwap(relay, None, clock=case.clock, wall_clock=case.clock)
        port = MetisPort(dex, case.session.authorized, Mock())
        orders = OrderPort()
        orders.fee = "0.047"
        client = KuCoin(rest=Rest(case.clock), clock=case.clock, wall=case.clock)
        bot = TradeCoordinator(case.session, "METIS", NetSwapExecution(dex, WALLET, port, lambda: KEY, None),
                               KuCoinExecution(client, orders, "1234", "METIS-USDT", None))
        policy = replace(case.policy, amount=Decimal(50))
        def receipt(identity, timeout):
            self.assertFalse(orders.sent)
            self.assertEqual(timeout, 30)
            nonce = relay.confirmed
            relay.confirmed = relay.pending = nonce + 1
            success = nonce == 5
            status = Status.SUCCESS if success else Status.FAILED
            return MetisRecord(Receipt(identity, nonce, WALLET, ROUTER, status, True, 110),
                               dex.cached.amount if success else 0, dex.cached.buy if success else 0,
                               10, 100, True, "buy" if success else None)
        with patch.object(port, "submit") as submit, patch.object(port, "receipt", side_effect=receipt), patch(
                "dex.netswap.adapter.sign_intent", wraps=sign_intent) as sign:
            self.assertEqual(bot.cycle(policy), "PENDING")
            self.assertEqual(bot.cycle(policy), "COMPLETE")
            self.assertEqual(submit.call_count, 2)
            self.assertEqual([c.args[1].gas_price for c in sign.call_args_list], [2*10**9, 2*10**9])
            self.assertEqual(len(orders.sent), 1)
        with sqlite3.connect(case.paths["kucoin"]) as db:
            pnl, = db.execute("SELECT realized FROM arb_trades").fetchone()
            self.assertEqual(Decimal(pnl), Decimal("9.81256799999999978"))
