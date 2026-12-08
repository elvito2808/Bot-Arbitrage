from dataclasses import replace
from decimal import Decimal
import errno
import logging
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from eth_abi import decode, encode
from hiero_sdk_python.crypto.private_key import PrivateKey

from dex.saucerswap import Balances, Deployment, SaucerSwap, Settings
from dex.saucerswap.config import HBAR_SCALE, USDC_SCALE, WEIBARS_PER_TINYBAR, atomic, long_zero
from dex.saucerswap.execution import Fee, Receipt, Status, TransactionJournal, check_preflight
from dex.saucerswap.native import unsigned_transaction
from dex.saucerswap.rpc import ABI, ReadOnlyRpc, RpcError, calldata
from dex.saucerswap.wallet import match_account_key
from logging_utils import worker_logging


ACCOUNT = long_zero("0.0.1001")


class Relay:
    """Synthetic JSON-RPC results using actual ABI encodings."""

    def __init__(self):
        self.methods = []
        self.calls = {}
        self.chain = 295
        self.price = 10**12
        self.gas = 100_000
        self.hashes = iter(())
        deployment = Deployment()
        factory = long_zero(deployment.factory)
        pool = long_zero(deployment.pool)
        router = long_zero(deployment.router)
        whbar = long_zero(deployment.whbar)
        usdc = long_zero(deployment.usdc)
        self.set_contract(router, "factory", factory)
        self.set_contract(factory, "getPair", pool)
        self.set_contract(pool, "factory", factory)
        self.set_contract(pool, "token0", usdc)
        self.set_contract(pool, "token1", whbar)
        self.set_contract(pool, "getReserves", 1_000_000 * USDC_SCALE, 2_000_000 * HBAR_SCALE, 9)
        self.set_contract(whbar, "decimals", 8)
        self.set_contract(usdc, "decimals", 6)
        self.set_contract(usdc, "balanceOf", 5000 * USDC_SCALE)
        self.set_contract(usdc, "allowance", 5000 * USDC_SCALE)
        self.set_contract(router, "getAmountsIn", (4990 * USDC_SCALE, 10_000 * HBAR_SCALE))
        self.set_contract(router, "getAmountsOut", (10_000 * HBAR_SCALE, 4900 * USDC_SCALE))

    def set_contract(self, target, method, *values):
        inputs, outputs = ABI[method]
        samples = {"uint256": 0, "address[]": [], "address": ACCOUNT}
        selector = calldata(method, *(samples[kind] for kind in inputs))[:10]
        self.calls[target, selector] = "0x" + encode(outputs, values).hex()

    def __call__(self, method, *args):
        self.methods.append(method)
        if method == "eth_call":
            request, block = args
            assert block == "0x9"
            return self.calls[request["to"], request["data"][:10]]
        if method == "eth_getBlockByNumber":
            return {"number": "0x9", "hash": next(self.hashes, "0x" + "aa" * 32)}
        return {
            "eth_chainId": hex(self.chain),
            "eth_blockNumber": "0x9",
            "eth_getBalance": hex(20_000 * 10**18),
            "eth_estimateGas": hex(self.gas),
            "eth_gasPrice": hex(self.price),
        }[method]


class SaucerSwapTest(unittest.TestCase):
    def setUp(self):
        self.rpc = Relay()
        self.now = 10
        self.dex = SaucerSwap(self.rpc, clock=lambda: self.now, wall_clock=lambda: 1000)

    def test_test_process_cannot_open_sockets(self):
        with self.assertRaises(PermissionError) as error:
            socket.socket()
        self.assertEqual(error.exception.errno, errno.EPERM)

    def test_configuration_and_conversions(self):
        self.assertEqual(long_zero("0.0.1456986"), "0x0000000000000000000000000000000000163b5a")
        self.assertEqual(atomic(Decimal("0.00000001"), HBAR_SCALE), 1)
        for kwargs in ({"amount": Decimal("0.000000001")}, {"fee_cap": Decimal("NaN")},
                       {"slippage_bps": 10000}, {"interval": True}, {"amount": Decimal("0")}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                Settings(**kwargs)
        with self.assertRaises(ValueError):
            Deployment(usdc="0.0.1456986")

    def test_abi_load_and_selector(self):
        self.assertEqual(calldata("getAmountsIn", 1, [ACCOUNT])[:10], "0x1f00ca74")
        self.assertEqual(calldata("getAmountsOut", 1, [ACCOUNT])[:10], "0xd06ca61f")
        self.assertEqual(calldata("getReserves"), "0x0902f1ac")

    def test_network_identity(self):
        self.dex.connect()
        self.rpc.chain = 296
        with self.assertRaisesRegex(RpcError, "chain"):
            self.dex.connect()

    def test_quote_exact_volume_and_reserve_order(self):
        quote = self.dex.quote()
        self.assertEqual(quote.amount, Decimal(10000))
        self.assertEqual(quote.buy_price, Decimal("0.499"))
        self.assertEqual(quote.sell_price, Decimal("0.49"))
        self.assertEqual(quote.liquidity.hbar, Decimal(2_000_000))
        self.assertEqual(quote.liquidity.usdc, Decimal(1_000_000))
        self.assertEqual(quote.liquidity.usdc_fee(1000), Decimal("0.000005"))
        self.assertEqual(self.dex.balances(ACCOUNT, quote.block).hbar_units, 20_000 * HBAR_SCALE)

    def test_unexpected_pair_rejected_before_pricing(self):
        self.rpc.set_contract(self.dex.factory, "getPair", ACCOUNT)
        with self.assertRaisesRegex(RpcError, "fixed pool"):
            self.dex.quote()

    def test_wrong_decimals_rejected(self):
        self.rpc.set_contract(self.dex.whbar, "decimals", 18)
        with self.assertRaisesRegex(RpcError, "decimals"):
            self.dex.quote()

    def test_bad_quote_amount_rejected(self):
        self.rpc.set_contract(self.dex.router, "getAmountsIn", (4990 * USDC_SCALE, 1))
        with self.assertRaisesRegex(RpcError, "fixed-volume"):
            self.dex.quote()

    def test_reorg_rejected(self):
        self.rpc.hashes = iter(("0x" + "bb" * 32, "0x" + "cc" * 32))
        with self.assertRaisesRegex(RpcError, "block changed"):
            self.dex.quote()

    def test_quote_expiration_at_boundary(self):
        quote = self.dex.quote()
        self.now = 15
        with self.assertRaisesRegex(RpcError, "expired"):
            self.dex.prepare("BUY", quote, ACCOUNT)

    def test_swap_deadline_slippage_and_native_value(self):
        quote = self.dex.quote()
        buy = self.dex.prepare("BUY", quote, ACCOUNT)
        sell = self.dex.prepare("SELL", quote, ACCOUNT)
        self.assertEqual(buy.deadline, 1030)
        self.assertEqual(sell.deadline, 1030)
        self.assertEqual(buy.usdc_limit, 4_990_499_000)
        self.assertEqual(sell.usdc_limit, 4_899_510_000)
        self.assertEqual(int(sell.transaction["value"], 16), 10_000 * 10**18)
        inputs = ABI["swapTokensForExactETH"][0]
        amount, limit, path, recipient, deadline = decode(inputs, bytes.fromhex(buy.transaction["data"][10:]))
        self.assertEqual((amount, limit, path, recipient, deadline),
                         (quote.hbar_units, buy.usdc_limit, (self.dex.usdc, self.dex.whbar), ACCOUNT, 1030))
        dust = self.dex.prepare("SELL", replace(quote, sell_usdc_units=1), ACCOUNT)
        self.assertEqual(dust.usdc_limit, 1)

    def test_read_only_estimation_and_cap(self):
        quote = self.dex.quote()
        buy = self.dex.prepare("BUY", quote, ACCOUNT)
        self.assertEqual(self.dex.estimate_relay_fee(buy, quote), 10_000_000)
        self.rpc.price *= 20
        with self.assertRaisesRegex(RpcError, "above cap"):
            self.dex.estimate_relay_fee(buy, quote)
        self.rpc.price = 0
        with self.assertRaises(RpcError):
            self.dex.estimate_relay_fee(buy, quote)
        transport = ReadOnlyRpc("https://example.invalid")
        for method in ("eth_sendTransaction", "eth_sendRawTransaction", "eth_sign"):
            with self.assertRaisesRegex(RpcError, "read-only"):
                transport(method)
        self.assertTrue(set(self.rpc.methods) <= ReadOnlyRpc.METHODS)

    def test_native_preflight_prerequisites_and_budget(self):
        quote = self.dex.quote()
        buy = self.dex.prepare("BUY", quote, ACCOUNT)
        balances = Balances(11 * HBAR_SCALE, 5000 * USDC_SCALE, 0)
        fee = Fee(5000, 10000)
        fees = dict.fromkeys(("associate_usdc", "approve_usdc", "swap"), fee)
        self.assertEqual(check_preflight(Settings(), buy, balances, False, fees),
                         ("associate_usdc", "approve_usdc", "swap"))
        with self.assertRaisesRegex(RpcError, "missing native fees"):
            check_preflight(Settings(), buy, balances, False, {"swap": fee})
        with self.assertRaisesRegex(RpcError, "exceeds the cap"):
            check_preflight(Settings(), buy, replace(balances, usdc_allowance=5000 * USDC_SCALE + 1), True, fees)
        with self.assertRaisesRegex(RpcError, "insufficient USDC"):
            check_preflight(Settings(), buy, replace(balances, usdc_units=1), True, fees)
        with self.assertRaisesRegex(RpcError, "after reserve"):
            check_preflight(Settings(), buy, replace(balances, hbar_units=10 * HBAR_SCALE), False, fees)
        with self.assertRaisesRegex(RpcError, "native fee"):
            check_preflight(Settings(), buy, balances, False, fees | {"swap": Fee(1, HBAR_SCALE + 1)})
        sell = self.dex.prepare("SELL", quote, ACCOUNT)
        with self.assertRaisesRegex(RpcError, "after reserve"):
            check_preflight(Settings(), sell, balances, True, {"swap": fee})

    def test_unsigned_sdk_operations_and_max_fee(self):
        quote = self.dex.quote()
        buy = self.dex.prepare("BUY", quote, ACCOUNT)
        sell = self.dex.prepare("SELL", quote, ACCOUNT)
        deployment = Deployment()
        associate = unsigned_transaction("associate_usdc", self.dex, deployment, "0.0.1001", buy)
        approval = unsigned_transaction("approve_usdc", self.dex, deployment, "0.0.1001", buy)
        swap = unsigned_transaction("swap", self.dex, deployment, "0.0.1001", sell, gas=100_000)
        for transaction in (associate, approval, swap):
            self.assertEqual(transaction.transaction_fee, HBAR_SCALE)
        body = swap.build_transaction_body()
        self.assertEqual(body.transactionFee, HBAR_SCALE)
        self.assertEqual(body.contractCall.amount, 10_000 * HBAR_SCALE)
        self.assertEqual(body.contractCall.contractID.contractNum, 3045981)
        self.assertEqual(body.contractCall.functionParameters, bytes.fromhex(sell.transaction["data"][2:]))
        self.assertEqual(associate.build_transaction_body().tokenAssociate.tokens[0].tokenNum, 456858)
        allowance = approval.build_transaction_body().cryptoApproveAllowance.tokenAllowances[0]
        self.assertEqual(allowance.amount, buy.usdc_limit)
        self.assertEqual(allowance.tokenId.tokenNum, 456858)
        self.assertEqual(allowance.spender.accountNum, 3045981)
        unsafe = replace(buy, usdc_limit=5001 * USDC_SCALE)
        with self.assertRaisesRegex(RpcError, "unsafe USDC"):
            unsigned_transaction("approve_usdc", self.dex, deployment, "0.0.1001", unsafe)

    def test_wallet_match_both_formats_and_mismatch(self):
        material = bytes(range(1, 33))
        ed = PrivateKey.from_bytes_ed25519(material)
        ec = PrivateKey.from_bytes_ecdsa(material)
        for kind, key in (("ED25519", ed), ("ECDSA", ec)):
            for export in (material, key.to_bytes_der()):
                self.assertEqual(match_account_key(export.hex(), key.public_key())[0], kind)
        with self.assertRaisesRegex(ValueError, "does not uniquely match"):
            match_account_key(ec.to_bytes_der().hex(), ed.public_key())
        secret = "synthetic-bad-secret"
        with self.assertRaises(ValueError) as error:
            match_account_key(secret, ed.public_key())
        self.assertNotIn(secret, str(error.exception))

    def test_transaction_reconciliation_and_duplicate_guard(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "journal.db"
            journal = TransactionJournal(path)
            journal.begin("HBAR", "tx-1")
            journal.begin("OTHER", "tx-2")
            lookup = Mock(side_effect=TimeoutError)
            reopened = TransactionJournal(path)
            self.assertEqual(reopened.reconcile("HBAR", lookup, 30).status, Status.UNKNOWN)
            lookup.assert_called_once_with("tx-1", 30)
            self.assertEqual(reopened.pending("HBAR"), "tx-1")
            self.assertEqual(reopened.reconcile("HBAR", lambda *_: Receipt("wrong", Status.SUCCESS), 30).status,
                             Status.UNKNOWN)
            with self.assertRaisesRegex(RpcError, "unresolved"):
                reopened.begin("HBAR", "tx-3")
            successful = Receipt("tx-1", Status.SUCCESS, 123, 456, 789)
            self.assertEqual(reopened.reconcile("HBAR", lambda *_: successful, 30), successful)
            self.assertIsNone(reopened.pending("HBAR"))
            with self.assertRaises(RpcError):
                reopened.begin("HBAR", "tx-1")
            reopened.begin("HBAR", "tx-3")
            failed = Receipt("tx-3", Status.FAILED)
            self.assertEqual(reopened.reconcile("HBAR", lambda *_: failed, 30), failed)
            self.assertIsNone(reopened.pending("HBAR"))
            self.assertEqual(reopened.pending("OTHER"), "tx-2")

    def test_worker_files_and_retention(self):
        with TemporaryDirectory() as folder:
            log, trade = worker_logging("HBAR", folder, "DEBUG")
            for handler in (*log.logger.handlers, *trade.logger.handlers):
                self.addCleanup(handler.close)
            log.debug("reserves collected")
            log.error("synthetic failure")
            trade.info("synthetic result")
            logs = Path(folder) / "HBAR"
            self.assertIn("reserves collected", (logs / "arbitrage_bot.log").read_text())
            self.assertIn("synthetic failure", (logs / "errors.log").read_text())
            self.assertIn("synthetic result", (logs / "trades.log").read_text())
            self.assertEqual(log.logger.handlers[0].backupCount, 7)
            self.assertEqual(log.logger.handlers[1].level, logging.ERROR)
            self.assertEqual(log.logger.handlers[1].backupCount, 0)


if __name__ == "__main__":
    unittest.main()
