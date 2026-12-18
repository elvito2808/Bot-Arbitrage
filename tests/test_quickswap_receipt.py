"""Synthetic Polygon type-2 receipts, no provider or signer."""
import unittest

from eth_abi import encode

from dex.quickswap.config import PAIR, ROUTER
from dex.quickswap.client import SWAP
from dex.quickswap.receipt import TRANSFER, Settlement, finalized
from rpc import RpcError

HASH, BLOCK, WALLET = "0x" + "ab" * 32, "0x" + "cd" * 32, "0x" + "ef" * 20


class ReceiptTests(unittest.TestCase):
    def fixture(self, buy=True):
        tokens = (PAIR.quote, PAIR.base) if buy else (PAIR.base, PAIR.quote)
        data = ("0x8803dbee" if buy else "0x38ed1739") + encode(
            SWAP, (PAIR.amount, 500, tokens, WALLET, 1700000000)).hex()
        numeric = dict(chainId=137, type=2, nonce=4, gas=150000, value=0,
                       maxFeePerGas=100, maxPriorityFeePerGas=3)
        common = {"from": WALLET, "to": ROUTER}
        self.expected = dict(common, **numeric, data=data)
        common.update(blockNumber="0x1", blockHash=BLOCK, transactionIndex="0x0")
        self.tx = dict(common, hash=HASH, input=data, **{k: hex(v) for k, v in numeric.items()})
        logs = []
        for token, src, dst in [(tokens[0], WALLET, PAIR.pool), (tokens[1], PAIR.pool, WALLET)]:
            amount = PAIR.amount if token == PAIR.base else (499 if buy else 501)
            topics = [TRANSFER] + ["0x" + addr[2:].zfill(64) for addr in (src, dst)]
            logs.append(dict(address=token, topics=topics, data=f"0x{amount:064x}",
                             transactionHash=HASH, blockHash=BLOCK, removed=False))
        self.receipt = dict(common, transactionHash=HASH, status="0x1", logs=logs,
                            gasUsed=hex(100000), effectiveGasPrice=hex(53))
        self.block = dict(number="0x1", hash=BLOCK, baseFeePerGas=hex(50))

    def rpc(self, method, *args):
        return {"eth_chainId": "0x89", "eth_getTransactionReceipt": self.receipt,
                "eth_getTransactionByHash": self.tx, "eth_getBlockByNumber": self.block}[method]

    def test_exact_amounts_and_fee(self):
        for buy in (True, False):
            self.fixture(buy)
            self.assertEqual(finalized(self.rpc, HASH, self.expected),
                             Settlement(True, PAIR.amount, 499 if buy else 501, 5300000))

    def test_pending_and_revert(self):
        self.fixture()
        self.receipt.update(status="0x0", logs=[])
        self.assertEqual(finalized(self.rpc, HASH, self.expected), Settlement(False, 0, 0, 5300000))
        self.block["number"] = "0x0"
        self.assertIsNone(finalized(self.rpc, HASH, self.expected))
        self.receipt = None
        self.assertIsNone(finalized(self.rpc, HASH, self.expected))

    def test_unresolved(self):
        for key, value in (("transactionHash", BLOCK), ("blockHash", HASH),
                           ("effectiveGasPrice", "0x1"), ("logs", []), ("status", "0x2")):
            self.fixture()
            self.receipt[key] = value
            with self.assertRaises(RpcError):
                finalized(self.rpc, HASH, self.expected)
        self.fixture()
        self.receipt["logs"][0]["data"] = f"0x{501:064x}"
        with self.assertRaises(RpcError):
            finalized(self.rpc, HASH, self.expected)
        self.fixture()
        self.tx["nonce"] = "0x5"
        with self.assertRaises(RpcError):
            finalized(self.rpc, HASH, self.expected)
