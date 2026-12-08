from decimal import Decimal
import os
from threading import Barrier
import unittest
from unittest.mock import Mock, patch

from Crypto.Hash import keccak
from eth_abi import decode, encode
import rlp

from dex.netswap import NetSwap
from dex.netswap.client import calldata
from dex.netswap.config import FACTORY, GAS_PRICE_ORACLE, METIS, M_USDT, PAIR, SHANGHAI_BLOCK
from dex.saucerswap import SaucerSwap
from dex.saucerswap.mirror import PublicMirror
from dex.saucerswap.rpc import RpcError
from hbar_simulation import IntegratedHbarWorker
from kucoin.client import KuCoin, UnverifiedFeeTax
from main_bot import main
from metis_simulation import IntegratedMetisWorker
from test_kucoin import Rest
from test_netswap import Relay, WALLET
from test_saucerswap import ACCOUNT, Relay as HederaRelay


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
            assert block == self.height
            data = bytes.fromhex(query["data"][2:])
            if data == calldata("getPair", METIS, M_USDT):
                return "0x" + encode(["address"], [PAIR]).hex()
            if query["to"] == GAS_PRICE_ORACLE:
                assert data[:4] == calldata("getL1Fee", b"")[:4]
                self.encoded.append(rlp.decode(decode(["bytes"], data[4:])[0]))
                return "0x" + encode(["uint256"], [987]).hex()
            return self.call(query)
        return super().__call__(method, *args)


class FinalIntegrationTest(unittest.TestCase):
    def test_source_derived_pair_is_only_available_to_market_observation(self):
        def digest(data):
            return keccak.new(digest_bits=256, data=data).digest()

        tokens = b"".join(sorted(bytes.fromhex(token[2:]) for token in (METIS, M_USDT)))
        init = bytes.fromhex("966d65068a6a30f10fd1fa814258637a34e059081d79daa94f3e2b6cec48e810")
        self.assertEqual(PAIR, "0x" + digest(b"\xff" + bytes.fromhex(FACTORY[2:]) + digest(tokens) + init)[-20:].hex())
        relay = MarketRelay()
        dex = NetSwap(relay, None)
        self.assertEqual(dex.observe_market().buy, relay.buy)
        with self.assertRaises(RpcError):
            dex.quote()
        relay.code = "0x"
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

    def test_mirror_checks_contract_id_relationship_and_pagination(self):
        mirror = PublicMirror()
        mirror._get = Mock(return_value={"contract_id": "0.0.1462797", "deleted": False, "evm_address": WALLET})
        self.assertEqual(mirror.contract_alias("0.0.1462797"), WALLET)
        with self.assertRaises(RpcError):
            mirror.contract_alias("0.0.1462798")
        for rows, expected in (
            ([], "unassociated"),
            ([{"token_id": "0.0.456858", "freeze_status": "FROZEN", "kyc_status": "GRANTED"}], "restricted"),
            ([{"token_id": "0.0.456858", "freeze_status": "UNFROZEN", "kyc_status": "GRANTED"}], "associated"),
        ):
            mirror._get.return_value = {"tokens": rows, "links": {"next": None}}
            self.assertEqual(mirror.relationship(ACCOUNT, "0.0.456858"), expected)
        mirror._get.return_value["links"]["next"] = "/api/v1/x"
        with self.assertRaises(RpcError):
            mirror.relationship(ACCOUNT, "0.0.456858")

    def test_mirror_does_not_treat_an_incomplete_hts_schedule_as_empty(self):
        mirror = PublicMirror()
        schedule = {"fixed_fees": [], "fractional_fees": []}
        mirror._get = Mock(return_value={"token_id": "0.0.456858", "type": "FUNGIBLE_COMMON",
                                         "custom_fees": schedule})
        self.assertFalse(mirror.token_fee_schedule_present("0.0.456858"))
        schedule["fractional_fees"].append({"net_of_transfers": True})
        self.assertTrue(mirror.token_fee_schedule_present("0.0.456858"))
        del schedule["fixed_fees"]
        with self.assertRaises(RpcError):
            mirror.token_fee_schedule_present("0.0.456858")

    def test_pool_alias_requires_mirror_to_match_factory_at_fixed_entity(self):
        relay = HederaRelay()
        mirror = Mock()
        dex = SaucerSwap(relay, mirror=mirror)
        original = dex.pool
        for (contract, selector), value in tuple(relay.calls.items()):
            if contract == original:
                relay.calls[WALLET, selector] = value
        relay.set_contract(dex.factory, "getPair", WALLET)
        mirror.contract_alias.return_value = ACCOUNT
        with self.assertRaises(RpcError):
            dex.quote()
        self.assertEqual(dex.pool, original)
        mirror.contract_alias.return_value = WALLET
        self.assertEqual(dex.quote().hbar_units, 10_000 * 10**8)
        self.assertEqual(dex.pool, WALLET)

    def test_kucoin_account_tax_keeps_direction_incomplete(self):
        rest = Mock()
        rest.request.return_value = [{"symbol": "METIS-USDT", "takerFeeRate": "0.002", "sellTaxRate": "0.001"}]
        market = KuCoin(rest=rest)
        self.assertEqual(market.taker_rate("METIS-USDT", "buy"), Decimal("0.002"))
        with self.assertRaises(UnverifiedFeeTax):
            market.taker_rate("METIS-USDT", "sell")
        rest.request.assert_called_once_with("fees", "METIS-USDT")

    def test_real_cli_workers_run_four_directions_with_public_synthetic_routes(self):
        def now():
            return 1_800_000_000.0

        class BalanceRelay(HederaRelay):
            def __call__(self, method, *args):
                if method == "eth_call" and args[1] == "latest":
                    args = (args[0], "0x9")
                return super().__call__(method, *args)

        class Market(KuCoin):
            def run(self, stop, logger=None, *, symbols=None):
                stop.wait(3)

        market = Market(rest=Rest(now), wall=now)
        relays = {"https://hedera.example": BalanceRelay(), "https://metis.example": MarketRelay()}
        barrier = Barrier(2, timeout=3)
        cycles = {}

        def run(worker, stop):
            cycles[worker.base] = worker.tick()
            barrier.wait()
            stop.set()

        with patch.dict(os.environ, {
            "HEDERA_RPC_URL": "https://hedera.example", "HEDERA_ACCOUNT_ADDRESS": ACCOUNT,
            "METIS_RPC_URL": "https://metis.example", "METIS_ACCOUNT_ADDRESS": WALLET,
        }, clear=True), patch("sys.argv", ["main_bot", "--integrated"]), patch("main_bot.load_dotenv"), patch(
            "main_bot.ReadOnlyRpc", side_effect=relays.__getitem__
        ), patch("main_bot.PublicMirror", return_value=Mock(relationship=Mock(return_value="associated"))), patch(
            "main_bot.worker_logging", return_value=(Mock(), Mock())
        ), patch("main_bot._market", return_value=market), patch("main_bot.signal.signal"), patch.object(
            IntegratedHbarWorker, "run", run
        ), patch.object(IntegratedMetisWorker, "run", run):
            self.assertEqual(main(), 0)
        self.assertEqual(set(cycles), {"HBAR", "METIS"})
        for _, result in cycles["HBAR"].directions:
            self.assertEqual(result.status, "partial")
            self.assertIsNone(result.estimated_profit)
        for _, result in cycles["METIS"].directions:
            self.assertEqual(result.status, "estimated")
            self.assertIsNotNone(result.estimated_profit)
            self.assertIsNone(result.bounded_profit)
            self.assertEqual(result.estimated_above_threshold, result.estimated_profit > Decimal("0.15"))
            self.assertEqual(result.funding, "unknown")
        self.assertFalse(any(route in {"balances", "fees"} for route, _ in market.rest.calls))
