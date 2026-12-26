"""Synthetic finalized Celo receipts; no provider, signer or transaction sender."""

import unittest

from eth_abi import encode

from dex.ubeswap.client import calldata
from dex.ubeswap.config import CHAIN_ID, PAIR, ROUTER
from dex.ubeswap.receipt import SWAP, TRANSFER, Settlement, finalized
from rpc import RpcError


HASH = "0x" + "ab" * 32
BLOCK_HASH = "0x" + "cd" * 32
WALLET = "0x" + "ef" * 20
BLOCK = hex(1000)
AMOUNT = 1000 * 10**18
BUY, SELL = 2008026080242730192580, 1992013962079806432986
MAX_FEE, TIP = 220, 20


def topic_address(value):
    return "0x" + value[2:].lower().zfill(64)


class CeloReceipt:
    def __init__(self):
        self.fixture()

    def fixture(self, buy=True):
        input_token, output_token = (
            (PAIR.quote, PAIR.base) if buy else (PAIR.base, PAIR.quote)
        )
        input_amount = BUY if buy else AMOUNT
        output_amount = AMOUNT if buy else SELL
        limit = BUY * 10001 // 10000 if buy else -(-SELL * 9999 // 10000)
        method = "swapTokensForExactTokens" if buy else "swapExactTokensForTokens"
        path = [input_token, output_token]
        self.data = calldata(method, AMOUNT, limit, path, WALLET, 130)
        self.expected = {
            "to": ROUTER, "chainId": CHAIN_ID, "nonce": 1, "type": 2, "value": 0,
            "gas": 150_000, "maxFeePerGas": MAX_FEE, "maxPriorityFeePerGas": TIP,
            "data": self.data,
        }
        common = {
            "from": WALLET, "to": ROUTER, "blockNumber": BLOCK,
            "blockHash": BLOCK_HASH, "transactionIndex": "0x0",
        }
        self.tx = dict(
            common, hash=HASH, input=self.data, chainId=hex(CHAIN_ID), nonce="0x1",
            type="0x2", value="0x0", gas=hex(self.expected["gas"]),
            maxFeePerGas=hex(MAX_FEE), maxPriorityFeePerGas=hex(TIP), accessList=[],
        )
        input_log = self.transfer(input_token, WALLET, PAIR.pool, input_amount, 0)
        output_log = self.transfer(output_token, PAIR.pool, WALLET, output_amount, 1)
        if buy:
            swap_amounts = (0, BUY, AMOUNT, 0)
        else:
            swap_amounts = (AMOUNT, 0, 0, SELL)
        self.swap_log = self.make_log(
            PAIR.pool,
            [SWAP, topic_address(ROUTER), topic_address(WALLET)],
            "0x" + encode(("uint256",) * 4, swap_amounts).hex(),
            2,
        )
        self.receipt = dict(
            common, transactionHash=HASH, status="0x1", gasUsed=hex(100_000),
            effectiveGasPrice=hex(120), logs=[input_log, output_log, self.swap_log],
        )
        self.block = {
            "number": BLOCK, "hash": BLOCK_HASH, "transactions": [HASH], "baseFeePerGas": hex(100),
        }

    def make_log(self, token, topics, data, index):
        return {
            "address": token, "topics": topics, "data": data, "transactionHash": HASH,
            "blockHash": BLOCK_HASH, "removed": False, "transactionIndex": "0x0",
            "logIndex": hex(index), "blockNumber": BLOCK,
        }

    def transfer(self, token, source, destination, amount, index):
        return self.make_log(
            token,
            [TRANSFER, topic_address(source), topic_address(destination)],
            "0x" + f"{amount:064x}",
            index,
        )

    def __call__(self, method, *args):
        if method == "eth_chainId":
            return hex(CHAIN_ID)
        if method == "eth_getTransactionReceipt":
            return self.receipt
        if method == "eth_getTransactionByHash":
            return self.tx
        if method == "eth_getBlockByNumber":
            return self.block
        raise AssertionError(f"unexpected RPC method: {method}")


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        self.rpc = CeloReceipt()

    def test_exact_buy_sell_and_network_fee(self):
        for buy in (True, False):
            with self.subTest(buy=buy):
                self.rpc.fixture(buy)
                self.assertEqual(
                    finalized(self.rpc, HASH, self.rpc.expected, sender=WALLET, base_decimals=18),
                    Settlement(True, AMOUNT, BUY if buy else SELL, 12_000_000),
                )

    def test_pending_and_reverted_receipts(self):
        self.rpc.receipt = None
        self.assertIsNone(finalized(self.rpc, HASH, self.rpc.expected, sender=WALLET, base_decimals=18))
        self.rpc.fixture()
        self.rpc.block["number"] = hex(999)
        self.assertIsNone(finalized(self.rpc, HASH, self.rpc.expected, sender=WALLET, base_decimals=18))
        self.rpc.fixture()
        self.rpc.receipt.update(status="0x0", logs=[])
        self.assertEqual(
            finalized(self.rpc, HASH, self.rpc.expected, sender=WALLET, base_decimals=18),
            Settlement(False, 0, 0, 12_000_000),
        )

    def test_unresolved_transaction_identity_and_finality(self):
        for mutate in (
            lambda: self.rpc.receipt.update(transactionHash=BLOCK_HASH),
            lambda: self.rpc.tx.update(nonce="0x2"),
            lambda: self.rpc.block.update(transactions=[]),
            lambda: self.rpc.block.update(hash=BLOCK_HASH.replace("cd", "ee")),
            lambda: self.rpc.receipt.update(blockHash=BLOCK_HASH.replace("cd", "ee")),
        ):
            with self.subTest(mutate=mutate):
                self.rpc.fixture()
                mutate()
                with self.assertRaises(RpcError):
                    finalized(self.rpc, HASH, self.rpc.expected, sender=WALLET, base_decimals=18)

    def test_bad_amounts_routes_and_log_evidence_fail_closed(self):
        mutations = (
            lambda: self.rpc.receipt["logs"][0].update(data="0x" + f"{BUY + 1:064x}"),
            lambda: self.rpc.receipt["logs"][1].update(data="0x" + f"{AMOUNT - 1:064x}"),
            lambda: self.rpc.swap_log.update(topics=[
                SWAP, topic_address(WALLET), topic_address(WALLET),
            ]),
            lambda: self.rpc.receipt["logs"].append(
                dict(self.rpc.swap_log, address=WALLET, logIndex="0x3")
            ),
            lambda: self.rpc.receipt["logs"].pop(),
            lambda: self.rpc.receipt["logs"].append(
                self.rpc.transfer(PAIR.base, WALLET, PAIR.pool, AMOUNT, 3)
            ),
        )
        for mutate in mutations:
            with self.subTest(mutate=mutate):
                self.rpc.fixture()
                mutate()
                with self.assertRaises(RpcError):
                    finalized(self.rpc, HASH, self.rpc.expected, sender=WALLET, base_decimals=18)
        self.rpc.fixture()
        with self.assertRaises(RpcError):
            finalized(self.rpc, HASH, self.rpc.expected, sender=WALLET, base_decimals=6)

    def test_bad_fee_or_chain_is_unresolved(self):
        self.rpc.receipt["effectiveGasPrice"] = hex(99)
        with self.assertRaises(RpcError):
            finalized(self.rpc, HASH, self.rpc.expected, sender=WALLET, base_decimals=18)
        self.rpc.fixture()
        with self.assertRaises(RpcError):
            finalized(lambda method, *args: "0x1" if method == "eth_chainId" else self.rpc(method, *args),
                      HASH, self.rpc.expected, sender=WALLET, base_decimals=18)


if __name__ == "__main__":
    unittest.main()
