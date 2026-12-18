"""Synthetic Polygon type-2 receipts, no provider or signer."""
import unittest

from eth_abi import encode

from dex.quickswap.config import PAIR, ROUTER
from dex.quickswap.receipt import TRANSFER, Settlement, finalized
from rpc import RpcError

SWAP = ("uint256", "uint256", "address[]", "address", "uint256")
HASH, BLOCK, WALLET = "0x" + "ab" * 32, "0x" + "cd" * 32, "0x" + "ef" * 20


class ReceiptTests(unittest.TestCase):
    def fixture(self, buy=True):
        tokens = (PAIR.quote, PAIR.base) if buy else (PAIR.base, PAIR.quote)
        data = ("0x8803dbee" if buy else "0x38ed1739") + encode(
            SWAP, (PAIR.amount, 500, tokens, WALLET, 1700000000)).hex()
        numeric = dict(chainId=137, type=2, nonce=4, gas=150000, value=0,
                       maxFeePerGas=100, maxPriorityFeePerGas=3)
        common = {"from": WALLET, "to": ROUTER}
        self.expected = dict(to=ROUTER, **numeric, data=data)
        common.update(blockNumber=hex(80_000_000), blockHash=BLOCK, transactionIndex="0x0")
        self.tx = dict(common, hash=HASH, input=data, **{k: hex(v) for k, v in numeric.items()})
        logs = []
        for token, src, dst in [(tokens[0], WALLET, PAIR.pool), (tokens[1], PAIR.pool, WALLET)]:
            amount = PAIR.amount if token == PAIR.base else (499 if buy else 501)
            topics = [TRANSFER] + ["0x" + addr[2:].zfill(64) for addr in (src, dst)]
            logs.append(dict(address=token, topics=topics, data=f"0x{amount:064x}",
                             transactionHash=HASH, blockHash=BLOCK, removed=False,
                             transactionIndex="0x0", logIndex=hex(len(logs)), blockNumber=common["blockNumber"]))
        self.receipt = dict(common, transactionHash=HASH, status="0x1", logs=logs,
                            gasUsed=hex(100000), effectiveGasPrice=hex(53))
        self.block = dict(number=common["blockNumber"], transactions=[HASH], hash=BLOCK, baseFeePerGas=hex(50))

    def rpc(self, method, *args):
        return {"eth_chainId": "0x89", "eth_getTransactionReceipt": self.receipt,
                "eth_getTransactionByHash": self.tx, "eth_getBlockByNumber": self.block}[method]

    def test_exact_amounts_and_fee(self):
        for buy in (True, False):
            self.fixture(buy)
            self.assertEqual(finalized(self.rpc, HASH, self.expected, sender=WALLET),
                             Settlement(True, PAIR.amount, 499 if buy else 501, 5300000))

    def test_pending_and_revert(self):
        self.fixture()
        self.receipt.update(status="0x0", logs=[])
        self.assertEqual(finalized(self.rpc, HASH, self.expected, sender=WALLET), Settlement(False, 0, 0, 5300000))
        self.block["number"] = "0x0"
        self.assertIsNone(finalized(self.rpc, HASH, self.expected, sender=WALLET))
        self.receipt = None
        self.assertIsNone(finalized(self.rpc, HASH, self.expected, sender=WALLET))

    def test_unresolved(self):
        for key, value in (("transactionHash", BLOCK), ("blockHash", HASH),
                           ("effectiveGasPrice", "0x1"), ("logs", []), ("status", "0x2")):
            self.fixture()
            self.receipt[key] = value
            with self.assertRaises(RpcError):
                finalized(self.rpc, HASH, self.expected, sender=WALLET)
        self.fixture()
        self.receipt["logs"][0]["data"] = f"0x{501:064x}"
        with self.assertRaises(RpcError):
            finalized(self.rpc, HASH, self.expected, sender=WALLET)
        self.fixture()
        self.tx["nonce"] = "0x5"
        with self.assertRaises(RpcError):
            finalized(self.rpc, HASH, self.expected, sender=WALLET)

    def test_canonical_membership(self):
        for hashes in (None, [], [BLOCK, HASH], [HASH, HASH], [BLOCK]):
            self.fixture()
            self.block["transactions"] = hashes
            with self.subTest(hashes=hashes), self.assertRaises(RpcError):
                finalized(self.rpc, HASH, self.expected, sender=WALLET)

    def test_log_attribution(self):
        for field in ("blockNumber", "transactionIndex", "transactionHash", "blockHash", "logIndex"):
            for missing in (True, False):
                self.fixture()
                log = self.receipt["logs"][0]
                if missing:
                    del log[field]
                else:
                    log[field] = "0x1"
                with self.subTest(field=field, missing=missing), self.assertRaises(RpcError):
                    finalized(self.rpc, HASH, self.expected, sender=WALLET)

    def fee_log(self):
        system = "0x" + "0"*36 + "1010"
        recipient = "0x7ee41d8a25641000661b1ef5e6ae8a00400466b0"
        topics = ["0x4dfe1bbbcf077ddc3e01291eea2d5c70c2b422b415d95645b9adcfd678cb1d63"]
        topics.extend("0x" + addr[2:].zfill(64) for addr in (system, WALLET, recipient))
        return dict(self.receipt["logs"][0], address=system, topics=topics, logIndex="0x2",
                    data="0x" + encode(["uint256"]*5, [300000, 500000, 10, 200000, 300010]).hex())

    def test_bor_fee(self):
        self.fixture()
        fee = self.fee_log()
        self.receipt["logs"].append(fee)
        self.assertEqual(finalized(self.rpc, HASH, self.expected, sender=WALLET),
                         Settlement(True, PAIR.amount, 499, 5300000))
        self.receipt.update(status="0x0", logs=[fee])
        self.assertEqual(finalized(self.rpc, HASH, self.expected, sender=WALLET),
                         Settlement(False, 0, 0, 5300000))

    def test_revert_ambiguity(self):
        self.fixture()
        fee = self.fee_log()
        for logs in ([self.receipt["logs"][0]], [fee, dict(fee, logIndex="0x3")],
                     [dict(fee, address=WALLET)], [dict(fee, data="0x" + "00"*160)],
                     [dict(fee, topics=fee["topics"][:-1])], [dict(fee, removed=True)]):
            self.receipt.update(status="0x0", logs=logs)
            with self.assertRaises(RpcError):
                finalized(self.rpc, HASH, self.expected, sender=WALLET)

    def test_fee_era_and_recipient(self):
        self.fixture()
        fee = self.fee_log()
        self.receipt.update(status="0x0", logs=[fee])
        fee["topics"][-1] = "0x" + "00"*32
        with self.assertRaises(RpcError):
            finalized(self.rpc, HASH, self.expected, sender=WALLET)
        self.fixture()
        fee = self.fee_log()
        self.receipt.update(status="0x0", logs=[fee])
        self.block["number"] = self.tx["blockNumber"] = self.receipt["blockNumber"] = fee["blockNumber"] = "0x1"
        with self.assertRaises(RpcError):
            finalized(self.rpc, HASH, self.expected, sender=WALLET)

    def test_unexpected_transfer_and_low_gas(self):
        self.fixture()
        logs = self.receipt["logs"]
        logs.append(dict(logs[0], address=WALLET, logIndex="0x2"))
        with self.assertRaises(RpcError):
            finalized(self.rpc, HASH, self.expected, sender=WALLET)
        self.fixture()
        self.receipt["gasUsed"] = "0x5208"
        with self.assertRaises(RpcError):
            finalized(self.rpc, HASH, self.expected, sender=WALLET)
