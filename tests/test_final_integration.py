from decimal import Decimal
import os
from tempfile import TemporaryDirectory
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from Crypto.Hash import keccak
from eth_abi import decode, encode
import rlp

from dex.netswap.config import DEFAULT_RPC, metis_endpoint
from dex.netswap import NetSwap
from dex.netswap.client import Intent, calldata
from dex.netswap.config import FACTORY, GAS_PRICE_ORACLE, METIS, M_USDT, PAIR, ROUTER, SHANGHAI_BLOCK
from rpc import RpcError
from kucoin.client import KuCoin, UnverifiedFeeTax
from kucoin.orders import settle
from main_bot import _run_workers_cli
from dex.netswap.simulation import IntegratedMetisWorker
from test_kucoin import Rest
from test_netswap import Relay, WALLET


class MarketRelay(Relay):
    def __init__(self, height=SHANGHAI_BLOCK):
        super().__init__()
        self.height = hex(height)
        self.pending = self.confirmed = 4
        self.encoded = []

    def __call__(self, method, *args):
        if method == "eth_blockNumber":
            return self.height
        if method == "eth_getBlockByNumber":
            return {"number": self.height, "hash": self.ref}
        if method == "eth_getTransactionCount":
            return hex(self.pending if args[1] == "pending" else self.confirmed)
        if method == "eth_call":
            query, block = args
            data = bytes.fromhex(query["data"][2:])
            assert block == self.height or (block == "latest" and data == calldata("getReserves"))
            if data == calldata("getPair", METIS, M_USDT):
                return "0x" + encode(["address"], [PAIR]).hex()
            if query["to"] == GAS_PRICE_ORACLE:
                assert data[:4] == calldata("getL1Fee", b"")[:4]
                self.encoded.append(rlp.decode(decode(["bytes"], data[4:])[0]))
                return "0x" + encode(["uint256"], [987]).hex()
            return self.call(query)
        return super().__call__(method, *args)


class FinalIntegrationTest(unittest.TestCase):
    @patch("connection_config.slot", return_value="primary")
    def test_rpc_config_uses_local_file_and_validates_https(self, _fixture_slot):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "rpc.local.toml"
            with patch("config.LOCAL_RPC_CONFIG", path):
                self.assertEqual(metis_endpoint(), DEFAULT_RPC)
                path.write_text('[rpc]\nold = "https://unused.example"\nmetis = "https://custom.example/private"\n')
                self.assertEqual(metis_endpoint(), "https://custom.example/private")
                path.write_text('[rpc]\nmetis = "http://custom.example/private"\n')
                with self.assertRaisesRegex(ValueError, "^configure a valid HTTPS RPC URL$"):
                    metis_endpoint()

    def test_source_derived_pair_available_without_manifest(self):
        def digest(data):
            return keccak.new(digest_bits=256, data=data).digest()

        tokens = b"".join(sorted(bytes.fromhex(token[2:]) for token in (METIS, M_USDT)))
        init = bytes.fromhex("966d65068a6a30f10fd1fa814258637a34e059081d79daa94f3e2b6cec48e810")
        self.assertEqual(PAIR, "0x" + digest(b"\xff" + bytes.fromhex(FACTORY[2:]) + digest(tokens) + init)[-20:].hex())
        relay = MarketRelay()
        dex = NetSwap(relay, None)
        self.assertEqual(dex.observe_market().buy, relay.buy)
        self.assertEqual(dex.quote().buy, relay.buy)
        relay.code = "0x"
        dex.validated = False
        with self.assertRaises(RpcError):
            dex.observe_market()

    def test_metis_l1_added_only_after_fork_with_unsigned_payload(self):
        for height, l1 in ((SHANGHAI_BLOCK - 1, None), (SHANGHAI_BLOCK, 987)):
            with self.subTest(height=height):
                relay = MarketRelay(height)
                dex = NetSwap(relay, None)
                quote = dex.observe_market()
                intent = dex.prepare("SELL", quote, WALLET)
                self.assertEqual(dex.observe_nonce(WALLET, quote), (4, 4))
                self.assertEqual(dex.estimate_network_fee(intent, quote, WALLET, 4),
                                 (100_000 * 10**9 + (l1 or 0), l1))
                if l1 is None:
                    self.assertFalse(relay.encoded)
                else:
                    packet, = relay.encoded
                    self.assertEqual(packet, [b"\x04", (10**9).to_bytes(4, "big"), (100_000).to_bytes(3, "big"),
                                              bytes.fromhex(intent.target[2:]), intent.value.to_bytes(9, "big"),
                                              intent.data])
                relay.pending = 3
                with self.assertRaises(RpcError):
                    dex.observe_nonce(WALLET, quote)

    def test_kucoin_account_tax_keeps_direction_incomplete(self):
        rest = Mock()
        rest.request.return_value = [{"symbol": "METIS-USDT", "takerFeeRate": "0.002", "sellTaxRate": "0.001"}]
        market = KuCoin(rest=rest)
        self.assertEqual(market.taker_rate("METIS-USDT", "buy"), Decimal("0.002"))
        with self.assertRaises(UnverifiedFeeTax):
            market.taker_rate("METIS-USDT", "sell")
        rest.request.assert_called_once_with("fees", "METIS-USDT")

    def test_finalized_metis_receipt_requires_chain_binding_and_counts_l1_once(self):
        identity = "0x" + "78" * 32
        for height, expected in ((SHANGHAI_BLOCK - 1, 21_000), (SHANGHAI_BLOCK, 21_015)):
            block = hex(height)
            common = {"blockHash": "0x" + "ab" * 32, "blockNumber": block, "from": WALLET,
                      "to": FACTORY, "transactionIndex": "0x0"}
            receipt = common | {"transactionHash": identity, "gasUsed": hex(21_000),
                                "effectiveGasPrice": "0x1", "status": "0x1", "l1Fee": "0xf"}
            tx = common | {"hash": identity, "nonce": "0x1", "gas": hex(21_000), "gasPrice": "0x1",
                           "v": hex(2 * 1088 + 35)}
            finalized = {"number": block, "hash": common["blockHash"]}
            rpc = Mock(side_effect=lambda method, *_: {
                "eth_chainId": hex(1088), "eth_getTransactionReceipt": receipt,
                "eth_getTransactionByHash": tx, "eth_getBlockByNumber": finalized,
            }[method])
            dex = NetSwap(rpc, None)
            self.assertEqual(dex.finalized_transaction(identity).network_fee, expected)
            if height >= SHANGHAI_BLOCK:
                del receipt["l1Fee"]
                with self.assertRaises(RpcError):
                    dex.finalized_transaction(identity)
                receipt["l1Fee"] = "0xf"
            finalized["number"] = hex(height - 1)
            self.assertIsNone(dex.finalized_transaction(identity))
            finalized["number"] = block
            tx["v"] = "0x1b"
            with self.assertRaises(RpcError):
                dex.finalized_transaction(identity)

    def test_metis_preserves_available_approval_fee_when_swap_cost_is_unknown(self):
        dex = NetSwap(MarketRelay(), None)
        quote = dex.observe_market()
        swap = dex.prepare("BUY", quote, WALLET)
        approval = Intent("APPROVE", M_USDT, calldata("approve", ROUTER, swap.limit), 0, swap.limit, swap.deadline)
        worker = IntegratedMetisWorker(dex, WALLET, Mock(), public_observation=True)
        with patch.object(dex, "estimate_network_fee", side_effect=[(10, 1), RpcError("state unavailable")]):
            self.assertEqual(worker._network_estimate(quote, swap, approval, True), (10, False))

    def test_kucoin_optional_regional_tax_only_omitted_under_verified_policy(self):
        payload = {"symbol": "METIS-USDT", "side": "buy", "type": "limit", "size": "1", "price": "10"}
        intent = {"payload": payload, "fee_currency": "USDT", "maximum_quote": "10.1",
                  "minimum_quote": "0", "net": "1"}
        fill = dict(payload, orderId="a", id=1, funds="10", fee="0.1", feeCurrency="USDT")
        row = {"id": "a", "dealSize": "1", "dealFunds": "10", "fee": "0.1", "feeCurrency": "USDT"}
        self.assertEqual(settle(row, [fill], intent | {"tax_free": True}).status, "FULL_FILL")
        self.assertEqual(settle(row, [fill | {"taxRate": "0.1"}], intent | {"tax_free": True}).status, "ANOMALOUS")

    def test_real_cli_workers_run_both_directions_with_public_synthetic_routes(self):
        def now():
            return 1_800_000_000.0

        class Market(KuCoin):
            def run(self, stop, logger=None, *, symbols=None):
                stop.wait(3)

        market = Market(rest=Rest(now), wall=now)
        relays = {"https://metis.example": MarketRelay()}
        cycles = {}

        def run(worker, stop):
            cycles[worker.base] = worker.tick()
            stop.set()

        with patch.dict(os.environ, {
            "METIS_ACCOUNT_ADDRESS": WALLET,
        }, clear=True), patch("sys.argv", ["main_bot", "--integrated"]), patch("main_bot.load_dotenv"), patch(
            "main_bot.ReadOnlyRpc", side_effect=relays.__getitem__
        ), patch("main_bot.metis_endpoint", return_value="https://metis.example"), patch(
            "main_bot.worker_logging", return_value=(Mock(), Mock())
        ), patch("main_bot._market", return_value=market), patch("main_bot.signal.signal"), patch.object(
            IntegratedMetisWorker, "run", run):
            self.assertEqual(_run_workers_cli(), 0)
        self.assertEqual(set(cycles), {"METIS"})
        for _, result in cycles["METIS"].directions:
            self.assertEqual(result.status, "estimated")
            self.assertIsNotNone(result.estimated_profit)
            self.assertIsNone(result.bounded_profit)
            self.assertEqual(result.estimated_above_threshold, result.estimated_profit > Decimal("0.15"))
            self.assertEqual(result.funding, "unknown")
        self.assertFalse(any(route in {"balances", "fees"} for route, _ in market.rest.calls))
