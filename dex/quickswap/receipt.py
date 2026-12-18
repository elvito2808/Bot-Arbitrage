"""Read-only reconciliation of a known Polygon QuickSwap V2 transaction."""
from dataclasses import dataclass
import re

from eth_abi import decode
from eth_abi.exceptions import DecodingError
from web3 import Web3

from config import address
from rpc import RpcError, quantity
from .config import CHAIN_ID, PAIR, ROUTER
from .client import SWAP, calldata

TRANSFER = Web3.to_hex(Web3.keccak(text="Transfer(address,address,uint256)"))


@dataclass(frozen=True)
class Settlement:
    success: bool
    base_atoms: int
    quote_atoms: int
    fee_wei: int


def _amounts(data, sender, logs, tx_hash, block_hash):
    raw = bytes.fromhex(data.removeprefix("0x"))
    args = decode(SWAP, raw[4:])
    amount, limit, path, recipient, _ = args
    buy = path == (PAIR.quote, PAIR.base)
    method = "swapTokensForExactTokens" if buy else "swapExactTokensForTokens"
    tokens = (PAIR.quote, PAIR.base) if buy else (PAIR.base, PAIR.quote)
    if (data != calldata(method, *args) or path != tokens
            or amount != PAIR.amount or not limit or recipient != sender):
        raise RpcError("unexpected fixed-volume swap")

    transfers = {}
    for log in logs:
        token = address(log["address"])
        topics = log["topics"]
        if token not in tokens or not topics or topics[0] != TRANSFER:
            continue
        if (len(topics) != 3 or token in transfers or log.get("removed") is not False
                or log["transactionHash"] != tx_hash or log["blockHash"] != block_hash
                or not re.fullmatch(r"0x[0-9a-fA-F]{64}", log["data"])):
            raise RpcError("ambiguous token transfer")
        route = (sender, PAIR.pool) if token == tokens[0] else (PAIR.pool, sender)
        if topics[1:] != ["0x" + addr[2:].zfill(64) for addr in route]:
            raise RpcError("unexpected transfer route")
        transfers[token] = int(log["data"], 16)
    quote = transfers.get(PAIR.quote)
    if (transfers.get(PAIR.base) != amount or not quote
            or (quote > limit if buy else quote < limit)):
        raise RpcError("missing or out-of-bounds swap amounts")
    return amount, quote


def finalized(rpc, tx_hash, expected):
    """Return None while pending. RpcError means unresolved, never a proved revert."""
    if not re.fullmatch(r"0x[0-9a-f]{64}", tx_hash):
        raise ValueError("invalid transaction hash")
    if quantity(rpc("eth_chainId")) != CHAIN_ID:
        raise RpcError("wrong chain")
    receipt = rpc("eth_getTransactionReceipt", tx_hash)
    if receipt is None:
        return None
    try:
        block = receipt["blockNumber"]
        final = rpc("eth_getBlockByNumber", "finalized", False)
        if quantity(block) > quantity(final["number"]):
            return None
        tx = rpc("eth_getTransactionByHash", tx_hash)
        canonical = rpc("eth_getBlockByNumber", block, False)
        block_hash = canonical["hash"]
        sender = address(expected["from"])
        fields = ("chainId", "type", "nonce", "value", "gas", "maxFeePerGas", "maxPriorityFeePerGas")
        if (canonical["number"] != block or not re.fullmatch(r"0x[0-9a-f]{64}", block_hash)
                or not re.fullmatch(r"0x[0-9a-f]{64}", final["hash"])
                or (block == final["number"] and block_hash != final["hash"])
                or rpc("eth_getBlockByNumber", final["number"], False)["hash"] != final["hash"]
                or receipt["transactionHash"] != tx_hash or tx["hash"] != tx_hash
                or tx["blockNumber"] != block or tx["blockHash"] != block_hash
                or receipt["blockHash"] != block_hash
                or quantity(tx["transactionIndex"]) != quantity(receipt["transactionIndex"])
                or any(address(row["to"]) != ROUTER or address(row["from"]) != sender
                       for row in (expected, tx, receipt))
                or expected["chainId"] != CHAIN_ID or expected["type"] != 2 or expected["value"]
                or any(quantity(tx[key]) != expected[key] for key in fields)
                or tx["input"] != expected["data"]):
            raise RpcError("transaction identity mismatch")
        status = quantity(receipt["status"])
        gas = quantity(receipt["gasUsed"])
        price = quantity(receipt["effectiveGasPrice"])
        rate = quantity(canonical["baseFeePerGas"]) + expected["maxPriorityFeePerGas"]
        if (status not in (0, 1) or not 0 < gas <= expected["gas"]
                or not price or price != min(rate, expected["maxFeePerGas"])):
            raise RpcError("invalid receipt status or gas")
        if not status:
            if receipt["logs"] != []:
                raise RpcError("unexpected logs on revert")
            return Settlement(False, 0, 0, gas * price)
        amounts = _amounts(tx["input"], sender, receipt["logs"], tx_hash, block_hash)
        return Settlement(True, *amounts, gas * price)
    except (KeyError, TypeError, ValueError, AttributeError, DecodingError) as error:
        raise RpcError("invalid receipt evidence") from error
