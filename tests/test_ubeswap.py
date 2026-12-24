"""Synthetic Celo Ubeswap responses; no RPC or wallet access."""

from contextlib import redirect_stdout
from dataclasses import replace
from io import StringIO
from decimal import Decimal
import unittest
from unittest.mock import patch

from eth_abi import decode, encode
from web3 import Web3

from dex.ubeswap import client as c
from dex.ubeswap.config import (
    CHAIN_ID, FACTORY, INIT_HASH, PAIR, ROUTER,
)
from rpc import RpcError, ReadOnlyRpc


WALLET = "0x" + "12" * 20
BLOCK = "0x64"
ANCHOR = "0x" + "ab" * 32
BASE_RESERVE = 10**24
QUOTE_RESERVE = 2 * 10**24
AMOUNT = 1000 * 10**18
BUY, SELL = 2008026080242730192580, 1992013962079806432986
WIRE = {
    "313ce567": ("decimals", "uint8"),
    "70a08231": ("balanceOf", "uint256"),
    "dd62ed3e": ("allowance", "uint256"),
    "c45a0155": ("factory", "address"),
    "e6a43905": ("getPair", "address"),
    "9aab9248": ("pairCodeHash", "bytes32"),
    "0dfe1681": ("token0", "address"),
    "d21220a7": ("token1", "address"),
    "0902f1ac": ("getReserves", "uint112,uint112,uint32"),
    "1f00ca74": ("getAmountsIn", "uint256[]"),
    "d06ca61f": ("getAmountsOut", "uint256[]"),
    "8803dbee": ("swapTokensForExactTokens", "uint256[]"),
    "38ed1739": ("swapExactTokensForTokens", "uint256[]"),
}


class Celo:
    def __init__(self):
        self.head = {
            "number": BLOCK, "timestamp": "0x64", "hash": ANCHOR,
            "gasLimit": "0x1c9c380", "baseFeePerGas": "0x64",
        }
        self.reads = {
            "eth_chainId": hex(CHAIN_ID), "eth_getCode": "0x6001",
            "eth_getBalance": hex(10**18), "eth_getTransactionCount": "0x1",
            "eth_gasPrice": "0x78", "eth_estimateGas": hex(90_000),
        }
        self.calls = {
            (ROUTER, "factory"): FACTORY,
            (FACTORY, "getPair"): PAIR.pool,
            (FACTORY, "pairCodeHash"): bytes.fromhex(INIT_HASH),
            (PAIR.pool, "factory"): FACTORY,
            (PAIR.pool, "token0"): PAIR.base,
            (PAIR.pool, "token1"): PAIR.quote,
            (PAIR.pool, "getReserves"): (BASE_RESERVE, QUOTE_RESERVE, 99),
            (PAIR.base, "decimals"): 18,
            (PAIR.quote, "decimals"): 18,
            (ROUTER, "getAmountsIn"): (BUY, AMOUNT),
            (ROUTER, "getAmountsOut"): (AMOUNT, SELL),
            ("balanceOf",): 10**30,
            ("allowance",): 10**30,
            (ROUTER, "swapTokensForExactTokens"): (BUY, AMOUNT),
            (ROUTER, "swapExactTokensForTokens"): (AMOUNT, SELL),
        }
        self.seen = []

    def __call__(self, method, *args):
        self.seen.append((method, *args))
        if method == "eth_getBlockByNumber":
            return self.head if args[0] == "latest" else self.reads.get("canonical", self.head)
        if method == "eth_getTransactionCount":
            return self.reads.get("pending", "0x1") if args[1] == "pending" else "0x1"
        if method != "eth_call":
            return self.reads[method]
        request, block = args
        assert block == BLOCK
        name, output = WIRE[request["data"][2:10]]
        value = self.calls.get((request["to"].lower(), name), self.calls.get((name,)))
        if isinstance(value, Exception):
            raise value
        types = output.split(",")
        values = (value,) if len(types) == 1 else value
        return "0x" + encode(types, values).hex()


class UbeswapTest(unittest.TestCase):
    def setUp(self):
        self.rpc = Celo()
        self.dex = c.Ubeswap(self.rpc, clock=lambda: 100)

    @patch("connection_config.slot", return_value="primary")
    def test_exact_pool_and_pricing_vector(self, _fixture_slot):
        self.assertEqual(c.CHAIN_ID, 42220)
        self.assertEqual(PAIR.base, "0x471ece3750da237f93b8e339c536989b8978a438")
        self.assertEqual(PAIR.quote, "0x918146359264c492bd6934071c6bd31c854edbc3")
        self.assertEqual(PAIR.pool, "0xb460f9ae1fea4f77107146c1960bb1c978118816")
        self.assertEqual((PAIR.base_symbol, PAIR.quote_symbol), ("CELO", "mcUSD"))
        self.assertEqual(c.pair_for(PAIR.base, PAIR.quote), PAIR.pool)
        self.assertEqual(c.atomic(PAIR.amount, 18), AMOUNT)
        quote = self.dex.quote()
        self.assertEqual((quote.amount, quote.buy, quote.sell), (AMOUNT, BUY, SELL))
        self.assertEqual(
            (quote.buy_price, quote.sell_price),
            (Decimal("2.00802608024273019258"), Decimal("1.992013962079806432986")),
        )
        self.assertEqual((quote.block, quote.timestamp, quote.expires), (100, 100, 110))
        self.assertIsInstance(c.Ubeswap().rpc, ReadOnlyRpc)

    def test_owner_candidate_reserve_fixture_and_readonly_cli(self):
        # Rounded owner-reported reserves are a synthetic fixture, not live proof.
        base, quote = 749_298 * 10**18, 32_555 * 10**18
        buy, sell = 43_636_303_820_977_591_373, 43_259_431_290_359_125_410
        self.rpc.calls[(PAIR.pool, "getReserves")] = (base, quote, 99)
        self.rpc.calls[(ROUTER, "getAmountsIn")] = (buy, AMOUNT)
        self.rpc.calls[(ROUTER, "getAmountsOut")] = (AMOUNT, sell)
        from tools import check_ubeswap
        with patch.object(check_ubeswap, "Ubeswap", return_value=self.dex), redirect_stdout(StringIO()) as output:
            self.assertEqual(check_ubeswap.main(), 0)
        message = output.getvalue()
        for expected in (PAIR.pool, "Liquidity OK", "749298", "32555", "BUY  1000 CELO", "SELL 1000 CELO",
                         "43.636303820977591373 mcUSD", "43.25943129035912541 mcUSD", "USD parity is not verified"):
            self.assertIn(expected, message)
        self.assertTrue(all(call[0] in {"eth_chainId", "eth_getBlockByNumber", "eth_getCode", "eth_call"}
                            for call in self.rpc.seen))

    def test_create2_is_independent_of_token_argument_order(self):
        self.assertEqual(c.pair_for(PAIR.quote, PAIR.base), PAIR.pool)

    def test_quote_uses_observed_token_decimals(self):
        buy, sell = 2_008_026_081, 1_992_013_962
        self.rpc.calls[(PAIR.pool, "getReserves")] = (BASE_RESERVE, 2 * 10**12, 99)
        self.rpc.calls[(PAIR.quote, "decimals")] = 6
        self.rpc.calls[(ROUTER, "getAmountsIn")] = (buy, AMOUNT)
        self.rpc.calls[(ROUTER, "getAmountsOut")] = (AMOUNT, sell)
        quote = self.dex.quote()
        self.assertEqual((quote.quote_decimals, quote.buy, quote.sell), (6, buy, sell))
        self.assertEqual((quote.buy_price, quote.sell_price),
                         (Decimal("2.008026081"), Decimal("1.992013962")))

    def test_invalid_amount_decimals_and_liquidity(self):
        self.assertEqual(c.atomic(Decimal("1"), 0), 1)
        self.assertEqual(c.prices(2, 997, 1)[0], 1001)
        for amount, decimals in (
            (Decimal("0"), 18), (Decimal("-1"), 18), (Decimal("NaN"), 18),
            (Decimal("0.0000000000000000001"), 18), (Decimal("1"), -1),
            (Decimal("1"), 78), (1, 18),
        ):
            with self.subTest(amount=amount, decimals=decimals), self.assertRaises(ValueError):
                c.atomic(amount, decimals)
        for args in (
            (10, 4, 10), (1, 5, 2), (2**112 - 1, 4, 1),
            (10, 2**112 - 1, 2), (0, 7, 1), (7, -1, 1), (7, 8, 0),
            (5, 3, -1), (10, 4, True), (10, 4, 1.0), (10, None, 1),
        ):
            with self.subTest(args=args), self.assertRaises(ValueError):
                c.prices(*args)

    def test_identity_failures(self):
        for key, bad in (
            ((ROUTER, "factory"), WALLET),
            ((FACTORY, "getPair"), WALLET),
            ((FACTORY, "pairCodeHash"), bytes.fromhex("11" * 32)),
            ((PAIR.pool, "factory"), WALLET),
            ((PAIR.pool, "token0"), PAIR.quote),
            ((PAIR.base, "decimals"), 78),
            ((PAIR.pool, "getReserves"), (0, QUOTE_RESERVE, 0)),
            ((ROUTER, "getAmountsIn"), (BUY + 1, AMOUNT)),
            ((ROUTER, "getAmountsOut"), (AMOUNT, SELL + 1)),
        ):
            with self.subTest(key=key), patch.dict(self.rpc.calls, {key: bad}), self.assertRaises(RpcError):
                self.dex.quote()
        with patch.dict(self.rpc.reads, {"eth_chainId": "0x1"}), self.assertRaisesRegex(RpcError, "chain"):
            self.dex.quote()
        with patch.dict(self.rpc.reads, {"eth_getCode": "0x"}), self.assertRaises(RpcError):
            self.dex.quote()
        bad_pair = replace(PAIR, pool=WALLET)
        with self.assertRaisesRegex(RpcError, "CREATE2"):
            c.Ubeswap(self.rpc, pair=bad_pair, clock=lambda: 100).quote()

    def test_pair_configuration_changes_trade_size_without_code_changes(self):
        pair = replace(PAIR, amount=Decimal("500"))
        amount = 500 * 10**18
        buy, sell = 1003510782472479971180, 996503243133298050921
        self.rpc.calls[(ROUTER, "getAmountsIn")] = (buy, amount)
        self.rpc.calls[(ROUTER, "getAmountsOut")] = (amount, sell)
        quote = c.Ubeswap(self.rpc, pair=pair, clock=lambda: 100).quote()
        self.assertEqual((quote.amount, quote.buy, quote.sell), (amount, buy, sell))

    def test_malformed_reads_and_stale_block(self):
        for raw in (None, "0x1234", "0x" + "ff" * 32):
            with self.subTest(raw=raw), self.assertRaises(RpcError):
                c.result("getReserves", raw)
        for field, value in (("hash", None), ("number", "0x01"), ("timestamp", "wrong")):
            with self.subTest(field=field), patch.dict(self.rpc.head, {field: value}), self.assertRaises(RpcError):
                self.dex.quote()
        with patch.dict(self.rpc.head, {"timestamp": "0x5a"}), self.assertRaisesRegex(RpcError, "stale"):
            self.dex.quote()
        with patch.dict(self.rpc.reads, {"canonical": dict(self.rpc.head, hash="0x" + "cd" * 32)}), \
                self.assertRaisesRegex(RpcError, "reorganized"):
            self.dex.quote()

    def test_unsigned_exact_output_and_exact_input_swaps(self):
        for side, selector, path, limit in (
            ("BUY", "0x8803dbee", (PAIR.quote, PAIR.base), BUY * 10001 // 10000),
            ("SELL", "0x38ed1739", (PAIR.base, PAIR.quote),
             -(-SELL * 9999 // 10000)),
        ):
            tx = self.dex.prepare(side, WALLET)
            self.assertEqual(tx["data"][:10], selector)
            self.assertEqual(
                decode(
                    ("uint256", "uint256", "address[]", "address", "uint256"),
                    bytes.fromhex(tx["data"][10:]),
                ),
                (AMOUNT, limit, path, WALLET, 130),
            )
            self.assertEqual(
                (tx["to"], tx["chainId"], tx["nonce"], tx["value"], tx["type"]),
                (Web3.to_checksum_address(ROUTER), CHAIN_ID, 1, 0, 2),
            )
            self.assertEqual((tx["gas"], tx["maxFeePerGas"], tx["maxPriorityFeePerGas"]),
                             (90_000, 220, 20))
            self.assertIn(("eth_call", {
                "to": path[0], "data": c.calldata("allowance", WALLET, ROUTER),
            }, BLOCK), self.rpc.seen)

    def test_balance_allowance_nonce_simulation_and_fee_guards(self):
        required_buy = BUY * 10001 // 10000
        for key, bad in (
            (("balanceOf",), required_buy - 1),
            (("allowance",), required_buy - 1),
        ):
            with self.subTest(key=key), patch.dict(self.rpc.calls, {key: bad}), self.assertRaisesRegex(
                    RpcError, "balance or Router allowance"):
                self.dex.prepare("BUY", WALLET)
        with patch.dict(self.rpc.reads, {"pending": "0x2"}), self.assertRaisesRegex(
                RpcError, "nonce"):
            self.dex.prepare("SELL", WALLET)
        with patch.dict(self.rpc.calls, {(ROUTER, "swapTokensForExactTokens"): (BUY, AMOUNT - 1)}), \
                self.assertRaisesRegex(RpcError, "simulation"):
            self.dex.prepare("BUY", WALLET)
        for reads, head in (
            ({"eth_gasPrice": "0x64"}, {}),
            ({"eth_estimateGas": "0x0"}, {}),
            ({"eth_getBalance": "0x1"}, {}),
            ({}, {"baseFeePerGas": None}),
            ({}, {"gasLimit": "0x5208"}),
        ):
            with self.subTest(reads=reads, head=head), patch.dict(self.rpc.reads, reads), \
                    patch.dict(self.rpc.head, head), self.assertRaises(RpcError):
                self.dex.prepare("BUY", WALLET)

    def test_input_and_deadline_validation(self):
        for kwargs in ({"bps": -1}, {"bps": 10000}, {"ttl": 0}, {"ttl": 1.5}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                self.dex.prepare("SELL", WALLET, **kwargs)
        with self.assertRaises(ValueError):
            self.dex.prepare("BUY", "0x" + "00" * 20)
        self.dex.clock = iter((100, 100, 100, 101)).__next__
        with self.assertRaisesRegex(RpcError, "deadline"):
            self.dex.prepare("SELL", WALLET, ttl=1)


if __name__ == "__main__":
    unittest.main()
