"""Synthetic Cronos responses only. Selectors are independent of the worker encoder."""
from dataclasses import replace
import unittest

from dex.mmfinance.config import FACTORY, PAIR, ROUTER
from dex.mmfinance.worker import inspect_pool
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
                self.rpc.answers[key] = word(1) if key[1] != "54cf2aeb" else word(1) * 2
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
