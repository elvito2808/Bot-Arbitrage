"""Synthetic Cronos responses only. Selectors are independent of the worker encoder."""
from dataclasses import replace
import unittest

from dex.mmfinance.config import FACTORY, PAIR, ROUTER
from dex.mmfinance.worker import inspect_pool, pool_address, qualify, amounts
from eth_abi import decode
from rpc import RpcError


def word(value):
    return f"{value:064x}" if isinstance(value, int) else value[2:].zfill(64)


class Fixture:
    def __init__(self, pair=PAIR):
        self.chain = "0x19"
        self.block = dict(number="0x64", hash="0x" + "11" * 32, timestamp="0x3e8")
        self.code = "0x6000"
        self.calls = []
        first, second = sorted((pair.base, pair.quote))
        self.answers = {
            (ROUTER, "ad5c4648"): word(PAIR.base),
            (FACTORY, "257671f5"): "7ae6954210575e79ea2402d23bc6a59c4146a6e6296118aa8b99c747afec8acf",
            (ROUTER, "a3ddb30b"): word(0),
            (PAIR.quote, "75f12b21"): word(0),
            (ROUTER, "c45a0155"): word(FACTORY),
            (pair.pool, "c45a0155"): word(FACTORY),
            (FACTORY, "e6a43905" + word(pair.base) + word(pair.quote)): word(pair.pool),
            (pair.pool, "0dfe1681"): word(first),
            (pair.pool, "d21220a7"): word(second),
            (pair.base, "313ce567"): word(pair.base_decimals),
            (pair.quote, "313ce567"): word(pair.quote_decimals),
            (pair.pool, "0902f1ac"): word(10**24) + word(10**11) + word(990),
            (pair.pool, "54cf2aeb"): word(23),
        }

    def __call__(self, method, *args):
        self.calls.append(method)
        if method == "eth_chainId":
            return self.chain
        if method == "eth_blockNumber":
            return "0x64"
        if method == "eth_getBlockByNumber" and args == ("0x64", False):
            return self.block
        if method == "eth_getCode" and args[1] == "0x64":
            return self.code
        if method == "eth_call" and args[1] == "0x64":
            return "0x" + self.answers[args[0]["to"], args[0]["data"][2:]]
        raise AssertionError(method)


class InspectionTests(unittest.TestCase):
    def setUp(self):
        self.rpc = Fixture()

    def inspect(self):
        return inspect_pool(self.rpc, clock=lambda: 1002)

    def test_owner_inputs_and_uninterpreted_fee(self):
        result = self.inspect()
        self.assertEqual(result["status"], "observations_only")
        self.assertEqual(result["amount_atomic"], str(500 * 10**18))
        self.assertEqual(result["swap_fee_raw"], "23")
        self.assertEqual(result["reserve_base"], str(10**24))
        self.assertEqual(len(result["runtime_keccak"]), 5)
        self.assertEqual(self.rpc.calls.count("eth_getBlockByNumber"), 2)

    def test_reversed_order_fixture(self):
        pair = replace(PAIR, base="0x" + "fe" * 20, base_symbol="FIX", amount_atomic=100)
        pair = replace(pair, pool=pool_address(pair))
        result = inspect_pool(Fixture(pair), pair, clock=lambda: 1002)
        self.assertEqual(result["reserve_base"], str(10**11))
        self.assertEqual(result["reserve_quote"], str(10**24))

    def test_disabled_invalid_and_wrong_network(self):
        with self.assertRaises(ValueError):
            replace(PAIR, quote=PAIR.base)
        with self.assertRaises(ValueError):
            replace(PAIR, amount_atomic=1.5)
        with self.assertRaises(RpcError):
            inspect_pool(self.rpc, replace(PAIR, enabled=False))
        self.assertFalse(self.rpc.calls)
        self.rpc.chain = "0x1"
        with self.assertRaises(RpcError):
            self.inspect()
        self.assertEqual(self.rpc.calls, ["eth_chainId"])

    def test_missing_code_and_invalid_responses(self):
        self.rpc.code = "0x"
        with self.assertRaises(RpcError):
            self.inspect()
        for key in self.rpc.answers:
            with self.subTest(key=key), self.assertRaises(RpcError):
                self.rpc = Fixture()
                self.rpc.answers[key] = word(1) * 2
                self.inspect()

    def test_insufficient_or_overflowing_reserves(self):
        for base, quote in [(PAIR.amount_atomic, 1), (10**24, 0), (2**112 - PAIR.amount_atomic, 1)]:
            self.rpc.answers[PAIR.pool, "0902f1ac"] = word(base) + word(quote) + word(1)
            with self.assertRaises(RpcError):
                self.inspect()

    def test_stale_future_or_reorganized(self):
        for now in [999, 1061]:
            with self.assertRaises(RpcError):
                inspect_pool(self.rpc, clock=lambda: now)

        def reorganize():
            self.rpc.block["hash"] = "0x" + "22" * 32
            return 1001

        with self.assertRaisesRegex(RpcError, "block changed"):
            inspect_pool(self.rpc, clock=reorganize)


ACCOUNT = "0x" + "12" * 20
SIZE = 500 * 10**18


class QuoteFixture(Fixture):
    def __init__(self):
        super().__init__()
        self.allowance = 2**256 - 1
        self.native = 10**18
        self.buy = 50140336
        self.sell = 49860127
        self.simulated = []

    def __call__(self, method, *args):
        if method == "eth_gasPrice":
            return hex(10**9)
        if method == "eth_getTransactionCount" and args == (ACCOUNT, "0x64"):
            return "0x5"
        if method == "eth_getBalance" and args == (ACCOUNT, "0x64"):
            return hex(self.native)
        if method == "eth_estimateGas" and args[1] == "0x64":
            return hex(120000)
        if method == "eth_call" and args[1] == "0x64":
            tx = args[0]
            key = tx["data"][2:]
            if key == "70a08231" + word(ACCOUNT):
                return "0x" + word(10**24)
            if key == "dd62ed3e" + word(ACCOUNT) + word(ROUTER):
                return "0x" + word(self.allowance)
            if tx["to"] == ROUTER:
                prefix = "0x" + word(32) + word(2)
                if key[:8] in ("8803dbee", "38ed1739"):
                    self.simulated.append(tx)
                    return prefix + (word(self.buy) + word(SIZE) if key[:8] == "8803dbee"
                                     else word(SIZE) + word(self.sell))
                if key == "1f00ca74" + word(SIZE) + word(64) + word(2) + word(PAIR.quote) + word(PAIR.base):
                    return prefix + word(self.buy) + word(SIZE)
                if key == "d06ca61f" + word(SIZE) + word(64) + word(2) + word(PAIR.base) + word(PAIR.quote):
                    return prefix + word(SIZE) + word(self.sell)
        return super().__call__(method, *args)


class PricingTests(unittest.TestCase):
    def test_owner_example_against_adjusted_invariant(self):
        base, quote = 3310075224131807000000000, 115960048596
        buy, sell = amounts(base, quote, SIZE, 17)
        self.assertEqual((buy, sell), (17548705, 17483811))
        invariant = base * quote * 10000
        self.assertLess((base - SIZE) * (quote * 10000 + (buy - 1) * 9983), invariant)
        self.assertGreaterEqual((base - SIZE) * (quote * 10000 + buy * 9983), invariant)
        self.assertGreaterEqual((quote - sell) * (base * 10000 + SIZE * 9983), invariant)
        self.assertLess((quote - sell - 1) * (base * 10000 + SIZE * 9983), invariant)

    def test_rounding_and_invalid_fee(self):
        self.assertEqual(amounts(2, 9, 1, 1000)[0], 11)
        for args in [(2, 9, 1, 0), (2, 9, 1, 1001), (10, 1, 1, 17),
                     (2, 2**112 - 1, 1, 17), (2, 9, 1.0, 17)]:
            with self.assertRaises(RpcError):
                amounts(*args)

    def test_read_only_default_and_router_disagreement(self):
        rpc = QuoteFixture()
        result = qualify(rpc, clock=lambda: 1002)
        self.assertEqual(result["buy_cost"], "50.140336")
        self.assertEqual(result["sell_price"], "0.099720254")
        self.assertFalse(rpc.simulated)
        rpc.buy += 1
        with self.assertRaisesRegex(RpcError, "disagree"):
            qualify(rpc, clock=lambda: 1002)

    def test_swaps_and_native_gas(self):
        rpc = QuoteFixture()
        result = qualify(rpc, account=ACCOUNT, clock=lambda: 1002)
        self.assertEqual(len(rpc.simulated), 2)
        for side, selector, limit, path in (
            ("buy", "0x8803dbee", 50145350, (PAIR.quote, PAIR.base)),
            ("sell", "0x38ed1739", 49855141, (PAIR.base, PAIR.quote)),
        ):
            tx = result[side]["unsigned"]
            self.assertEqual((tx["to"], tx["value"], tx["chainId"]), (ROUTER, "0x0", "0x19"))
            self.assertEqual(tx["data"][:10], selector)
            self.assertEqual(decode(["uint256", "uint256", "address[]", "address", "uint256"],
                                    bytes.fromhex(tx["data"][10:])), (SIZE, limit, path, ACCOUNT, 1032))
            self.assertEqual(result[side]["estimated_fee_wei"], "120000000000000")

    def test_funding_pause_and_expiry(self):
        rpc = QuoteFixture()
        rpc.allowance = 0
        result = qualify(rpc, account=ACCOUNT, clock=lambda: 1002)
        self.assertNotIn("unsigned", result["buy"])
        self.assertFalse(rpc.simulated)
        rpc.allowance = 10**24
        rpc.native = 0
        with self.assertRaisesRegex(RpcError, "native CRO"):
            qualify(rpc, account=ACCOUNT, clock=lambda: 1002)
        with self.assertRaisesRegex(RpcError, "expired"):
            qualify(rpc, clock=lambda: 1010)
        rpc.answers[PAIR.quote, "75f12b21"] = word(1)
        with self.assertRaisesRegex(RpcError, "paused"):
            qualify(rpc, clock=lambda: 1002)


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        from dex.mmfinance.receipt import TRANSFER, SWAP, topic
        from dex.mmfinance.worker import calldata

        self.identity = "0x" + "31" * 32
        self.block = dict(number="0x64", hash="0x" + "aa" * 32, timestamp="0x3e8",
                          transactions=[self.identity])
        common = dict(blockNumber="0x64", blockHash=self.block["hash"], transactionIndex="0x0")
        self.tx = dict(common, to=ROUTER, hash=self.identity, value="0x0", gas="0x20000",
                       chainId="0x19", **{"from": ACCOUNT})
        self.receipt = dict(common, transactionHash=self.identity, to=ROUTER, status="0x1",
                            gasUsed="0x10000", effectiveGasPrice="0x2", **{"from": ACCOUNT})
        self.side = "buy"

        def event(n, target, signature, sender, recipient, *values):
            return dict(common, transactionHash=self.identity, address=target, logIndex=hex(n),
                        removed=False, topics=[signature, topic(sender), topic(recipient)],
                        data="0x" + "".join(map(word, values)))

        self.event = event
        self.tx["input"] = calldata("swapTokensForExactTokens", SIZE, 500, [PAIR.quote, PAIR.base],
                                    ACCOUNT, 1032)
        self.receipt["logs"] = [
            event(0, PAIR.quote, TRANSFER, ACCOUNT, PAIR.pool, 499),
            event(1, PAIR.base, TRANSFER, PAIR.pool, ACCOUNT, SIZE),
            event(2, PAIR.pool, SWAP, ROUTER, ACCOUNT, 0, 499, SIZE, 0),
        ]

    def check(self):
        from dex.mmfinance.receipt import reconcile

        def rpc(method, *args):
            return {"eth_chainId": "0x19", "eth_getTransactionByHash": self.tx,
                    "eth_getTransactionReceipt": self.receipt,
                    "eth_getBlockByNumber": self.block}[method]

        return reconcile(rpc, self.identity, ACCOUNT, self.side, 500, 1032)

    def test_confirmed_buy_reverted_and_pending(self):
        self.assertEqual(self.check(), dict(status="confirmed", base_atomic=SIZE, quote_atomic=499,
                                            fee_wei=131072))
        self.receipt.update(status="0x0", logs=[])
        self.assertEqual(self.check(), dict(status="reverted", fee_wei=131072))
        self.receipt = None
        self.assertIsNone(self.check())

    def test_sell_and_mismatched_event(self):
        from dex.mmfinance.receipt import TRANSFER, SWAP
        from dex.mmfinance.worker import calldata
        self.side = "sell"
        self.tx["input"] = calldata("swapExactTokensForTokens", SIZE, 500, [PAIR.base, PAIR.quote],
                                    ACCOUNT, 1032)
        self.receipt["logs"] = [
            self.event(0, PAIR.base, TRANSFER, ACCOUNT, PAIR.pool, SIZE),
            self.event(1, PAIR.quote, TRANSFER, PAIR.pool, ACCOUNT, 501),
            self.event(2, PAIR.pool, SWAP, ROUTER, ACCOUNT, SIZE, 0, 0, 501),
        ]
        self.assertEqual(self.check()["quote_atomic"], 501)
        self.receipt["logs"][1]["data"] = "0x" + word(500)
        with self.assertRaises(RpcError):
            self.check()

    def test_wrong_transaction_and_unfinalized(self):
        self.block["number"] = "0x63"
        self.assertIsNone(self.check())
        self.block["number"] = "0x64"
        self.block["transactions"] = ["0x" + "55" * 32]
        with self.assertRaises(RpcError):
            self.check()
