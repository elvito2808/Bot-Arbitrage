from dataclasses import replace
from decimal import Decimal
import logging
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import Mock

from eth_abi import decode, encode
from eth_account import Account
from eth_account._utils.legacy_transactions import Transaction
from eth_utils import keccak

from dex.netswap import Deployment, NetSwap
from dex.netswap.client import ABI, calldata
from dex.netswap.config import CHAIN_ID, FACTORY, METIS, M_USDT, NATIVE_SCALE, ROUTER, native_units
from dex.netswap.execution import Execution, Fee, Journal, NonceEvidence, Receipt, intent_hash, plan_trade
from dex.netswap.worker import MetisWorker
from dex.saucerswap.evidence import runtime_hash
from dex.saucerswap.execution import Status
from dex.saucerswap.opportunity import MarketQuote
from dex.saucerswap.rpc import ReadOnlyRpc, RpcError
from main_bot import run_workers

KEY = bytes(range(1, 33))
WALLET = Account.from_key(KEY).address.lower()
PAIR = "0x" + "12" * 20
BLOCK = "0x12"
HASH = "0x" + "ab" * 32
BASE = 100_000 * NATIVE_SCALE
STABLE = 900_000 * 10**6
SIZE = 50 * NATIVE_SCALE


class Relay:
    def __init__(self):
        self.chain = CHAIN_ID
        self.code = "0x6001"
        self.ref = HASH
        self.allowance = 5000 * 10**6
        self.native = 100 * NATIVE_SCALE
        self.token0 = M_USDT
        self.buy = STABLE * SIZE * 1000 // ((BASE - SIZE) * 997) + 1
        self.sell = SIZE * 997 * STABLE // (BASE * 1000 + SIZE * 997)
        self.methods = []

    def __call__(self, method, *args):
        self.methods.append(method)
        if method == "eth_call":
            request, block = args
            assert block == BLOCK or (block == "latest" and request["data"] == "0x" + calldata("getReserves").hex())
            return self.call(request)
        return {
            "eth_chainId": hex(self.chain),
            "eth_blockNumber": BLOCK,
            "eth_getBlockByNumber": {"number": BLOCK, "hash": self.ref},
            "eth_getCode": self.code,
            "eth_getBalance": hex(self.native),
            "eth_estimateGas": hex(100_000),
            "eth_gasPrice": hex(10**9),
        }[method]

    def call(self, request):
        values = {
            "factory": (FACTORY,), "Metis": (METIS,), "getPair": (PAIR,), "feeRate": (3,),
            "token0": (self.token0,), "token1": (METIS,),
            "getReserves": (STABLE, BASE, 1),
            "decimals": (18 if request["to"] == METIS else 6,),
            "balanceOf": (5000 * 10**6,), "allowance": (self.allowance,),
            "getAmountsIn": ((self.buy, SIZE),), "getAmountsOut": ((SIZE, self.sell),),
        }
        for method, result in values.items():
            samples = {"address": WALLET, "uint256": 0, "address[]": []}
            inputs, outputs = ABI[method]
            if request["data"].startswith("0x" + calldata(method, *(samples[k] for k in inputs))[:4].hex()):
                return "0x" + encode(outputs, result).hex()
        raise AssertionError("unexpected ABI call")


class Transport:
    def __init__(self, relay, journal):
        self.relay, self.journal = relay, journal
        self.sent = []
        self.timeout = 0
        self.status = Status.SUCCESS
        self.l1_estimate = 0
        self.l1 = 10**14
        self.wrong_nonce = False

    def nonce(self, wallet, quote):
        return len(self.sent)

    def nonce_evidence(self, wallet, quote):
        nonce = self.nonce(wallet, quote)
        return NonceEvidence(wallet, CHAIN_ID, quote.block_hash, nonce, nonce)

    def estimate(self, intent, wallet, nonce, quote):
        return Fee(100_000, 10**9, self.l1_estimate, self.l1, intent_hash(intent, wallet, nonce), quote.block_hash)

    def submit(self, packet):
        tx_hash = "0x" + keccak(packet).hex()
        tx = Transaction.from_bytes(packet)
        assert Account.recover_transaction(packet).lower() == WALLET
        assert tx.v in (CHAIN_ID * 2 + 35, CHAIN_ID * 2 + 36)
        pending = self.journal.pending(WALLET)
        assert pending[0:2] == (tx_hash, tx.nonce)
        assert pending[2]["data"] == tx.data.hex()
        self.sent.append((tx_hash, tx))
        assert tx.to.hex() == ROUTER[2:]
        if self.status is None:
            raise TimeoutError

    def receipt(self, tx_hash, timeout):
        self.timeout = timeout
        if self.status is None:
            return None
        observed, tx = self.sent[-1]
        return Receipt(observed, tx.nonce + self.wrong_nonce, WALLET, "0x" + tx.to.hex(),
                       self.status, True, 10**14)


class NetSwapTest(unittest.TestCase):
    def setUp(self):
        self.relay = Relay()
        self.now = 10
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        digest = runtime_hash(self.relay.code)
        self.dex = NetSwap(self.relay, Deployment(PAIR, digest, digest, digest, digest, digest),
                           clock=lambda: self.now, wall_clock=lambda: 1000)
        self.path = Path(self.directory.name) / "journal.db"
        self.journal = Journal(self.path)
        self.port = Transport(self.relay, self.journal)
        self.reservations = Mock()
        self.reservations.available.return_value = True
        self.reservations.reserve.return_value = True
        self.key = Mock(return_value=KEY)

    def market(self, size):
        return MarketQuote(size, Decimal("430"), Decimal("480"), Decimal("1"), Decimal("1"), self.now + 5)

    def executor(self, journal=None, authorize=lambda: True):
        return Execution(self.dex, WALLET, journal or self.journal, self.port, self.market,
                         self.reservations, load_key=self.key, authorize=authorize)

    def plan(self, side, market=None):
        quote = self.dex.quote()
        return plan_trade(self.dex, side, quote, WALLET, self.dex.balances(WALLET, quote.block),
                          market or self.market(quote.amount), self.port.estimate, 0)

    def test_native_precision_and_exact_route(self):
        self.assertEqual(native_units(Decimal("0.000000000000000001")), 1)
        quote = self.dex.quote()
        self.assertEqual((quote.amount, quote.buy, quote.sell, quote.fee_rate),
                         (SIZE, self.relay.buy, self.relay.sell, 3))
        self.assertEqual((quote.native_reserve, quote.stable_reserve), (BASE, STABLE))
        buy = self.dex.prepare("BUY", quote, WALLET)
        sell = self.dex.prepare("SELL", quote, WALLET)
        self.assertEqual(buy.limit, self.relay.buy * 10001 // 10000)
        self.assertEqual(sell.limit, -(-self.relay.sell * 9999 // 10000))
        self.assertEqual(sell.value, SIZE)
        self.assertEqual(decode(ABI["swapTokensForExactMetis"][0], buy.data[4:]),
                         (SIZE, buy.limit, (M_USDT, METIS), WALLET, 1030))
        self.assertEqual(decode(ABI["swapExactMetisForTokens"][0], sell.data[4:]),
                         (sell.limit, (METIS, M_USDT), WALLET, 1030))

    def test_deployment_chain_pool_fee_and_staleness_guards(self):
        for field, value, message in (("chain", 1, "chain"), ("code", "0x6002", "code mismatch"),
                                      ("token0", WALLET, "pair tokens"), ("buy", 1, "reserve math")):
            before = getattr(self.relay, field)
            setattr(self.relay, field, value)
            with self.subTest(field=field), self.assertRaisesRegex(RpcError, message):
                self.dex.quote()
            setattr(self.relay, field, before)
        quote = self.dex.quote()
        self.now += 5
        with self.assertRaisesRegex(RpcError, "expired"):
            self.dex.prepare("SELL", quote, WALLET)
        self.dex.deployment = None
        with self.assertRaisesRegex(RpcError, "unexpected Router"):
            self.dex.quote()

    def test_successful_plan_logs_bounded_fees_for_each_side(self):
        self.dex.logger = logging.getLogger("test.netswap.plan")
        self.port.l1_estimate = 10**13
        self.port.l1 = 3 * 10**13
        expected_maximum = 10**14 + self.port.l1
        quote = self.dex.quote()
        network_cost = Decimal(quote.stable_fee(expected_maximum)) / 10**6
        for side in ("BUY", "SELL"):
            with self.subTest(side=side):
                with self.assertLogs(self.dex.logger, level="DEBUG") as logs:
                    plan = self.plan(side)
                self.assertEqual(plan.maximum, expected_maximum)
                self.assertEqual([intent.operation for intent, _ in plan.steps], [side])
                self.assertEqual(logs.records[-1].getMessage(),
                                 f"{side} execution gas and L1 bounds {[(10**14, 10**13, 3 * 10**13)]}; "
                                 f"network m.USDT={network_cost}; profit={plan.profit}")
        self.key.assert_not_called()
        self.assertFalse(self.port.sent)

    def test_fee_bounds_allowance_reserve_and_no_second_pool_fee(self):
        self.dex.logger = logging.getLogger("test.netswap.guards")
        plan = self.plan("BUY")
        self.assertEqual([intent.operation for intent, _ in plan.steps], ["BUY"])
        quote = self.dex.quote()
        expected = Decimal("479") - Decimal(plan.steps[0][0].limit + quote.stable_fee(plan.maximum)) / 10**6
        self.assertEqual(plan.profit, expected)
        self.assertEqual(plan.maximum, 2 * 10**14)
        self.relay.native = 51 * NATIVE_SCALE
        with self.assertRaisesRegex(RpcError, "reserve"):
            self.plan("SELL")
        self.relay.native = 100 * NATIVE_SCALE
        self.relay.allowance = 5001 * 10**6
        with self.assertRaisesRegex(RpcError, "allowance"):
            self.plan("BUY")
        self.port.l1 = None
        with self.assertRaisesRegex(RpcError, "L1 fees"):
            self.plan("SELL")

    def test_profit_equal_to_threshold_never_signs(self):
        profit = self.plan("BUY").profit
        self.dex.settings = replace(self.dex.settings, profit_threshold=profit)
        with self.assertRaisesRegex(RpcError, "strictly above"):
            self.executor().attempt("BUY")
        self.key.assert_not_called()

    def test_l2_diagnostic_is_separate_from_complete_fee(self):
        quote = self.dex.quote()
        swap = self.dex.prepare("SELL", quote, WALLET)
        self.assertEqual(self.dex.diagnostic_gas(swap, quote, WALLET), (100_000, 10**9))
        self.port.l1 = 10**18
        with self.assertRaisesRegex(RpcError, "above cap"):
            self.plan("SELL")
        self.key.assert_not_called()

    def test_stale_opposing_quote_blocks_signing(self):
        market = replace(self.market(SIZE), expires=self.now)
        with self.assertRaisesRegex(RpcError, "fresh full-volume"):
            self.plan("BUY", market)
        self.key.assert_not_called()

    def test_low_allowance_blocks_buy_without_signing(self):
        self.relay.allowance = 0
        with self.assertRaisesRegex(RpcError, "allowance"):
            self.executor().attempt("BUY")
        self.key.assert_not_called()
        self.assertFalse(self.port.sent)
        self.assertIsNone(self.journal.pending(WALLET))
        self.assertEqual(self.plan("SELL").steps[0][0].operation, "SELL")

    def test_timeout_restart_mismatch_and_duplicate_reconciliation(self):
        self.port.status = None
        self.assertEqual(self.executor().attempt("SELL"), Status.UNKNOWN)
        restarted = self.executor(Journal(self.path))
        self.port.status = Status.FAILED
        self.port.wrong_nonce = True
        self.assertEqual(restarted.attempt("BUY"), Status.UNKNOWN)
        self.reservations.release.assert_not_called()
        self.port.wrong_nonce = False
        self.assertEqual(restarted.attempt("BUY").status, Status.FAILED)
        self.assertEqual(len(self.port.sent), 1)
        prior = self.port.sent[0][0]
        self.reservations.release.assert_called_once_with(prior)
        self.port.nonce = lambda *_: 0
        with self.assertRaisesRegex(RpcError, "nonce already used"):
            restarted.attempt("SELL")
        self.assertEqual(len(self.port.sent), 1)

    def test_signing_requires_authorization_and_matching_key(self):
        with self.assertRaisesRegex(RpcError, "disabled"):
            self.executor(authorize=None).attempt("BUY")
        self.key.assert_not_called()
        self.key.return_value = b"\x01" * 32
        with self.assertRaisesRegex(RpcError, "matching or signing"):
            self.executor().attempt("BUY")
        self.assertFalse(self.port.sent)

    def test_simulation_reload_and_unknown_block(self):
        execution = self.executor()
        worker = MetisWorker(self.dex, WALLET, market_quote=self.market, observation=self.port,
                             reservations=self.reservations, execution=execution, clock=lambda: self.now)
        with self.assertRaisesRegex(RpcError, "Normal is disabled"):
            worker.control("RELOAD", {"mode": "Normal"})
        self.assertEqual({item.side for item in worker.tick().opportunities}, {"BUY", "SELL"})
        self.key.assert_not_called()
        self.reservations.reserve.assert_not_called()
        self.assertTrue(set(self.relay.methods) <= ReadOnlyRpc.METHODS)
        self.port.status = None
        execution.attempt("SELL")
        self.assertEqual(worker.control("RELOAD", {"enabled": False}), "DEFERRED")
        self.assertEqual(worker.tick().receipt, Status.UNKNOWN)
        self.assertTrue(self.dex.settings.enabled)
        self.port.status = Status.SUCCESS
        self.assertEqual(worker.tick().receipt.status, Status.SUCCESS)
        self.assertIsNone(worker.tick().quote)
        self.assertFalse(self.dex.settings.enabled)

    def test_failed_metis_cycle_does_not_stop_peer(self):
        first_tick = Event()
        worker = MetisWorker(self.dex, WALLET, clock=lambda: self.now)
        self.relay.chain = 1

        def failed_cycle():
            try:
                worker._cycle()
            finally:
                first_tick.set()

        worker.tick = failed_cycle

        class Peer:
            def run(self, stop):
                if not first_tick.wait(2):
                    return
                stop.set()

        stop = Event()
        run_workers([worker, Peer()], stop)
        self.assertTrue(first_tick.is_set())
        self.assertTrue(stop.is_set())
