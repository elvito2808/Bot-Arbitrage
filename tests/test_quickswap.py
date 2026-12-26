"""Synthetic Polygon responses only. Oracle values from compiled QuickSwap Router02."""
from dataclasses import replace
from decimal import Decimal
from io import BytesIO, StringIO
import json
import unittest
from unittest.mock import Mock, patch

import requests
from eth_account.typed_transactions import TypedTransaction
from eth_abi import decode, encode
from web3 import Web3

from dex.quickswap import client as c
from dex.quickswap.config import FACTORY, PAIR, ROUTER, NATIVE, NATIVE_DECIMALS
from rpc import RpcError, ReadOnlyRpc
from tools import check_quickswap

WALLET = "0x" + "12" * 20
BUY, SELL = 1250782651, 1218705822
AMOUNT = 10**22
BLOCK = "0x20"
# Independently fixed wire selectors and response types, not derived from client.ABI.
WIRE = {
    "c45a0155": ("factory", "address"), "e6a43905": ("getPair", "address"),
    "0dfe1681": ("token0", "address"), "d21220a7": ("token1", "address"),
    "313ce567": ("decimals", "uint8"), "0902f1ac": ("getReserves", "uint112,uint112,uint32"),
    "70a08231": ("balanceOf", "uint256"), "dd62ed3e": ("allowance", "uint256"),
    "1f00ca74": ("getAmountsIn", "uint256[]"), "d06ca61f": ("getAmountsOut", "uint256[]"),
    "8803dbee": ("swapTokensForExactTokens", "uint256[]"),
    "38ed1739": ("swapExactTokensForTokens", "uint256[]"),
}


class Polygon:
    def __init__(self):
        self.head = dict(number=BLOCK, timestamp=hex(100), hash="0x" + "ab"*32,
                         gasLimit=hex(30_000_000), baseFeePerGas="0x64")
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
        assert block == self.head["number"]
        name, output = WIRE[tx["data"][2:10]]
        value = self.calls.get((tx["to"], name), self.calls.get(name))
        if isinstance(value, Exception):
            raise value
        types = output.split(",")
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
        with patch.object(self.dex, "pair", p):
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
        with patch.object(self.dex, "pair", replace(PAIR, pool=WALLET)), self.assertRaises(RpcError):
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
            self.assertEqual(decode(("uint256", "uint256", "address[]", "address", "uint256"), bytes.fromhex(tx["data"][10:])),
                             (AMOUNT, limit, path, WALLET, 130))
            self.assertEqual((tx["to"], tx["chainId"], tx["nonce"], tx["value"]), (Web3.to_checksum_address(ROUTER), 137, 1, 0))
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

    def test_type2_unsigned_hashes(self):
        for side, digest in (
            ("BUY", "43431630b2ba125f4f73cc5cb04c8faa188e0fc56c5514ebcc80b3e5bbfa4358"),
            ("SELL", "f28665d59e5005077e9501b68110804a1eda73c96c94ae7d32d6b978e4d46e45"),
        ):
            tx = self.dex.prepare(side, WALLET)
            self.assertTrue(Web3.is_checksum_address(tx["to"]))
            self.assertNotIn("from", tx)
            self.assertEqual(TypedTransaction.from_dict(tx).hash().hex(), digest)

    def test_gas_limits(self):
        self.assertEqual(c.minimum_gas("0x0001", 73440255), 21020)
        self.assertEqual(c.minimum_gas("0x0001", 73440256), 21050)
        self.rpc.head["number"] = hex(80_000_000)
        for gas in (21000, 24000, 30_000_001):
            with patch.dict(self.rpc.reads, eth_estimateGas=hex(gas)), self.assertRaises(RpcError):
                self.dex.prepare("BUY", WALLET)

    def test_malformed_reads(self):
        for key, bad in (("hash", None), ("number", "0x01"), ("timestamp", -1),
                         ("gasLimit", None), ("baseFeePerGas", "wrong")):
            with patch.dict(self.rpc.head, {key: bad}), self.assertRaises(RpcError):
                self.dex.prepare("SELL", WALLET)
        for raw in (None, "0x" + "ff"*32, "0x" + "00"*128):
            with self.assertRaises(RpcError):
                c.result("getReserves", raw)

    def test_active_netswap_continues(self):
        from dex.netswap import Settings
        from dex.netswap.worker import MetisWorker
        dex = Mock(settings=Settings(enabled=True))
        first, second = object(), object()
        dex.quote.side_effect = [first, second]
        worker = MetisWorker(dex, WALLET)
        self.assertIs(worker.tick().quote, first)
        self.rpc.calls["getPair"] = RpcError("synthetic transport failure")
        with self.assertRaises(RpcError):
            self.dex.quote()
        self.assertIs(worker.tick().quote, second)
        dex.connect.assert_called_once()

    def test_owner_command_through_web3(self):
        rpc = ReadOnlyRpc("https://example.invalid")
        adapter = rpc._session.get_adapter("https://example.invalid")

        def reply(row):
            return {"jsonrpc": "2.0", "id": row["id"],
                    "result": self.rpc(row["method"], *row["params"])}

        def exchange(request, **kwargs):
            body = json.loads(request.body)
            payload = [reply(row) for row in reversed(body)] if isinstance(body, list) else reply(body)
            response = requests.Response()
            response.status_code = 200
            response.raw = BytesIO(json.dumps(payload).encode())
            return response

        self.rpc.head["timestamp"] = hex(int(c.time()))
        with patch.object(adapter, "send", side_effect=exchange), patch.object(
                c, "ReadOnlyRpc", return_value=rpc), patch("sys.stdout", new_callable=StringIO) as out:
            self.assertEqual(check_quickswap.main(), 0)
        for field in ("chain 137", PAIR.pool, "Contract checks passed", "remain unverified",
                      "Liquidity OK", "1000000 ORBS", "123456.000000 USDC.e",
                      "BUY  10000 ORBS costs 1250.782651 USDC.e",
                      "SELL 10000 ORBS yields 1218.705822 USDC.e", "expires"):
            self.assertIn(field, out.getvalue())
        self.assertEqual({call[0] for call in self.rpc.seen},
                         {"eth_chainId", "eth_getBlockByNumber", "eth_getCode", "eth_call"})
        self.assertEqual({call[1] for call in self.rpc.seen if call[0] == "eth_getCode"},
                         {FACTORY, ROUTER, PAIR.base, PAIR.quote, PAIR.pool})
        calls = [row[1] for row in self.rpc.seen if row[0] == "eth_call"]
        self.assertEqual(len(calls), 10)
        router_calls = {tx["data"] for tx in calls if tx["to"] == ROUTER}
        self.assertEqual(router_calls, {
            "0xc45a0155",
            "0x1f00ca74" + encode(["uint256", "address[]"], [AMOUNT, [PAIR.quote, PAIR.base]]).hex(),
            "0xd06ca61f" + encode(["uint256", "address[]"], [AMOUNT, [PAIR.base, PAIR.quote]]).hex(),
        })

    def test_command_suppresses_unusable_quotes(self):
        for mapping, key, value in (
            (self.rpc.reads, "eth_chainId", "0x1"), (self.rpc.reads, "eth_getCode", "0x00"),
            (self.rpc.calls, "getPair", WALLET), (self.rpc.calls, "getReserves", (1, 0, 0)),
            (self.rpc.calls, "getReserves", (10**12, AMOUNT, 0)),
            (self.rpc.calls, "getAmountsIn", (BUY+1, AMOUNT)),
            (self.rpc.calls, "getAmountsOut", (AMOUNT, SELL-1)),
            (self.rpc.calls, "getAmountsOut", RpcError("timeout")),
            (self.rpc.head, "timestamp", hex(90)), (self.rpc.head, "timestamp", hex(101)),
            (self.rpc.reads, "canonical", dict(self.rpc.head, hash="0x"+"cd"*32)),
        ):
            with self.subTest(key=key), patch.dict(mapping, {key: value}), patch.object(
                    check_quickswap, "QuickSwap", return_value=self.dex), patch(
                    "sys.stdout", new_callable=StringIO) as out, patch("sys.stderr", new_callable=StringIO) as err:
                self.assertEqual(check_quickswap.main(), 1)
                self.assertEqual(out.getvalue(), "")
                self.assertIn("No quote available", err.getvalue())
