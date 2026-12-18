"""Synthetic Polygon responses only. Oracle values from compiled QuickSwap Router02."""
from dataclasses import replace
from decimal import Decimal
import unittest
from unittest.mock import patch

from eth_abi import decode, encode
from web3 import Web3

from dex.quickswap import client as c
from dex.quickswap.config import FACTORY, PAIR, ROUTER, NATIVE, NATIVE_DECIMALS
from rpc import RpcError, ReadOnlyRpc

WALLET = "0x" + "12" * 20
BUY, SELL = 1250782651, 1218705822
AMOUNT = 10**22
BLOCK = "0x20"
SELECTORS = {
    Web3.keccak(text=f"{method}({','.join(args)})")[:4].hex(): method
    for method, (args, _) in c.ABI.items()
}


class Polygon:
    def __init__(self):
        self.head = dict(number=BLOCK, timestamp=hex(100), hash="0x" + "ab"*32,
                         baseFeePerGas="0x64")
        self.reads = {
            "eth_chainId": "0x89", "eth_getCode": "0x6001", "eth_getBalance": hex(10**18),
            "eth_getTransactionCount": "0x1", "eth_gasPrice": "0x78", "eth_estimateGas": hex(90000),
        }
        self.calls = {
            "factory": FACTORY, "getPair": PAIR.pool, "token0": PAIR.quote, "token1": PAIR.base,
            (PAIR.base, "decimals"): 18, (PAIR.quote, "decimals"): 6,
            "getReserves": (123456000000, 10**24, 99),
            "getAmountsIn": (BUY, AMOUNT), "getAmountsOut": (AMOUNT, SELL),
            "balanceOf": 10**26, "allowance": 10**26,
            "swapTokensForExactTokens": (BUY, AMOUNT), "swapExactTokensForTokens": (AMOUNT, SELL),
        }
        self.seen = []

    def __call__(self, method, *args):
        self.seen.append((method, *args))
        if method == "eth_getBlockByNumber":
            return self.head if args[0] == "latest" else self.reads.get("canonical", self.head)
        if method == "eth_getTransactionCount" and args[1] == "pending":
            return self.reads.get("pending", "0x1")
        if method != "eth_call":
            return self.reads[method]
        tx, block = args
        assert block == BLOCK
        name = SELECTORS[tx["data"][2:10]]
        value = self.calls.get((tx["to"], name), self.calls.get(name))
        if isinstance(value, Exception):
            raise value
        types = c.ABI[name][1]
        return "0x" + encode(types, (value,) if len(types) == 1 else value).hex()


class Qualification(unittest.TestCase):
    def setUp(self):
        self.rpc = Polygon()
        self.dex = c.QuickSwap(self.rpc, clock=lambda: 100)

    def test_network_and_sdk_vector(self):
        self.assertEqual((c.CHAIN_ID, NATIVE, NATIVE_DECIMALS), (137, "POL", 18))
        self.assertIsInstance(c.QuickSwap().rpc, ReadOnlyRpc)
        self.assertEqual(c.pair_for(PAIR.quote, PAIR.base), PAIR.pool)
        q = self.dex.quote()
        self.assertEqual((q.amount, q.buy, q.sell), (AMOUNT, BUY, SELL))
        self.assertEqual((q.buy_price, q.sell_price), (Decimal("0.1250782651"), Decimal("0.1218705822")))
        self.assertEqual((q.timestamp, q.expires, q.block), (100, 110, 32))
        self.assertTrue(all(call[0] in ReadOnlyRpc.METHODS for call in self.rpc.seen))

    def test_reverse_order_same_addresses(self):
        p = replace(PAIR, base=PAIR.quote, quote=PAIR.base, base_decimals=6, quote_decimals=18)
        self.rpc.calls["getReserves"] = (10**24, 123456000000, 0)
        with patch.object(c, "PAIR", p):
            self.assertEqual(self.dex.quote().buy, BUY)

    def test_rounding_and_invalid_liquidity(self):
        self.assertEqual(c.prices(2, 997, 1)[0], 1001)
        for args in [(2, 1, 1), (10, 4, 10), (1, 5, 2), (2**112-1, 4, 1),
                     (10, 2**112-1, 2), (0, 7, 1), (7, -1, 1), (7, 8, 0),
                     (5, 3, -1), (10, 4, True), (10, 4, 1.0), (10, None, 1)]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                c.prices(*args)

    def test_mismatches(self):
        for key, bad in [((ROUTER, "factory"), WALLET), ((PAIR.pool, "factory"), WALLET),
                         ("getPair", WALLET), ("token0", PAIR.base), ("token1", WALLET),
                         ((PAIR.base, "decimals"), 8), ((PAIR.quote, "decimals"), 18),
                         ("getAmountsOut", (AMOUNT, SELL+1)), ("getReserves", RpcError("timeout"))]:
            with self.subTest(key=key), patch.dict(self.rpc.calls, {key: bad}), self.assertRaises(RpcError):
                self.dex.quote()
        with patch.object(c, "PAIR", replace(PAIR, pool=WALLET)), self.assertRaises(RpcError):
            self.dex.quote()
        for key, value in [("eth_chainId", "0x1"), ("eth_getCode", "0x"),
                           ("canonical", dict(self.rpc.head, hash="0x" + "22"*32))]:
            with patch.dict(self.rpc.reads, {key: value}), self.assertRaises(RpcError):
                self.dex.quote()
        with self.assertRaises(RpcError):
            c.result("getReserves", "0x1234")

    def test_unsigned_swaps(self):
        for side, selector, path, limit in (
            ("BUY", "0x8803dbee", (PAIR.quote, PAIR.base), BUY*10001//10000),
            ("SELL", "0x38ed1739", (PAIR.base, PAIR.quote), -(-SELL*9999//10000)),
        ):
            tx = self.dex.prepare(side, WALLET)
            self.assertEqual(tx["data"][:10], selector)
            self.assertEqual(decode(c.SWAP, bytes.fromhex(tx["data"][10:])),
                             (AMOUNT, limit, path, WALLET, 130))
            self.assertEqual((tx["to"], tx["chainId"], tx["nonce"], tx["value"]), (ROUTER, 137, 1, 0))
            self.assertEqual((tx["type"], tx["gas"], tx["maxFeePerGas"], tx["maxPriorityFeePerGas"]),
                             (2, 90000, 220, 20))
            self.assertIn(("eth_call", {"to": path[0], "data": c.calldata("allowance", WALLET, ROUTER)},
                           BLOCK), self.rpc.seen)

    def test_funding_and_simulation(self):
        for side, needed in (("BUY", BUY*10001//10000), ("SELL", AMOUNT)):
            for field in ("balanceOf", "allowance"):
                with patch.dict(self.rpc.calls, {field: needed-1}), self.assertRaises(RpcError):
                    self.dex.prepare(side, WALLET)
        for key, bad in (("eth_gasPrice", "0x64"), ("eth_getBalance", hex(220*90000-1)),
                         ("eth_estimateGas", "0x0"), ("pending", "0x2")):
            with patch.dict(self.rpc.reads, {key: bad}), self.assertRaises(RpcError):
                self.dex.prepare("BUY", WALLET)
        with patch.dict(self.rpc.calls, swapTokensForExactTokens=(BUY, 1)), self.assertRaises(RpcError):
            self.dex.prepare("BUY", WALLET)

    def test_time_and_limits(self):
        for kwargs in ({"bps": -1}, {"bps": 10000}, {"ttl": 0}, {"ttl": 1.5}):
            with self.assertRaises(ValueError):
                self.dex.prepare("SELL", WALLET, **kwargs)
        for end in (101, 110):
            self.dex.clock = iter([100, 100, end, end]).__next__
            with self.assertRaises(RpcError):
                self.dex.prepare("SELL", WALLET, ttl=1)

    def test_failure_is_local(self):
        from dex.netswap import NetSwap, Settings
        from dex.netswap.worker import MetisWorker
        worker = MetisWorker(NetSwap(None, None, Settings()), WALLET)
        worker.control("RELOAD", {"enabled": False})
        self.rpc.calls["getPair"] = RpcError("synthetic transport failure")
        with self.assertRaises(RpcError):
            self.dex.quote()
        self.assertIsNone(worker.tick().quote)
