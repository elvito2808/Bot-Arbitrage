"""Read-only finality and swap-transfer attribution for Celo Ubeswap V2."""

from dataclasses import dataclass
import re

from eth_abi import decode
from eth_abi.exceptions import DecodingError
from web3 import Web3

from config import address
from rpc import RpcError, quantity
from .client import atomic, calldata
from .config import CHAIN_ID, PAIR, ROUTER, Pair


TRANSFER = "0x" + Web3.keccak(text="Transfer(address,address,uint256)").hex()
SWAP = "0x" + Web3.keccak(text="Swap(address,uint256,uint256,uint256,uint256,address)").hex()
SWAP_ARGS = ("uint256", "uint256", "address[]", "address", "uint256")


@dataclass(frozen=True)
class Settlement:
    success: bool
    base_atoms: int
    quote_atoms: int
    fee_wei: int


def _topic_address(value):
    if not isinstance(value, str) or not re.fullmatch(r"0x[0-9a-fA-F]{64}", value):
        raise RpcError("malformed event address")
    return "0x" + value[-40:].lower()


def _events(receipt):
    logs = receipt["logs"]
    if not isinstance(logs, list):
        raise RpcError("invalid Celo receipt logs")
    seen = set()
    for log in logs:
        index = quantity(log["logIndex"])
        if (index in seen or log["removed"] is not False
                or any(log[key] != receipt[key] for key in
                       ("transactionHash", "transactionIndex", "blockHash", "blockNumber"))):
            raise RpcError("inconsistent Celo receipt logs")
        seen.add(index)
    return logs


def _amounts(data, sender, logs, base_decimals, pair):
    try:
        raw = bytes.fromhex(data.removeprefix("0x"))
        amount, limit, path, recipient, deadline = decode(SWAP_ARGS, raw[4:])
    except (ValueError, TypeError, DecodingError):
        raise RpcError("invalid Ubeswap swap input") from None
    buy = path == (pair.quote, pair.base)
    if not buy and path != (pair.base, pair.quote):
        raise RpcError("unexpected Ubeswap route")
    method = "swapTokensForExactTokens" if buy else "swapExactTokensForTokens"
    if (data != calldata(method, amount, limit, list(path), recipient, deadline)
            or type(amount) is not int or amount != atomic(pair.amount, base_decimals)
            or type(limit) is not int or limit <= 0
            or recipient != sender):
        raise RpcError("unexpected Ubeswap fixed-volume swap")

    transfers = {}
    swap = None
    for log in logs:
        token = address(log["address"])
        topics = log["topics"]
        if not isinstance(topics, list) or not topics:
            raise RpcError("malformed Celo receipt log topics")
        if topics[0].lower() == SWAP:
            if (token != PAIR.pool or swap is not None or len(topics) != 3
                    or _topic_address(topics[1]) != ROUTER
                    or _topic_address(topics[2]) != sender
                    or not re.fullmatch(r"0x[0-9a-fA-F]{256}", log["data"])):
                raise RpcError("ambiguous Ubeswap Pair Swap event")
            swap = decode(("uint256",) * 4, bytes.fromhex(log["data"][2:]))
            continue
        if topics[0].lower() != TRANSFER:
            continue
        if token not in (pair.base, pair.quote):
            raise RpcError("unexpected token transfer in Ubeswap receipt")
        if (token in transfers or len(topics) != 3
                or not re.fullmatch(r"0x[0-9a-fA-F]{64}", log["data"])):
            raise RpcError("ambiguous Ubeswap token transfer")
        transfers[token] = (
            _topic_address(topics[1]), _topic_address(topics[2]), int(log["data"], 16)
        )

    if swap is None:
        raise RpcError("missing Ubeswap Pair Swap event")
    token0, token1 = sorted((pair.base, pair.quote))
    amount0_in, amount1_in, amount0_out, amount1_out = swap
    if buy:
        input_token, output_token = pair.quote, pair.base
        input_amount = amount1_in if input_token == token1 else amount0_in
        output_amount = amount0_out if output_token == token0 else amount1_out
        input_transfer = transfers.get(input_token)
        output_transfer = transfers.get(output_token)
        if (amount0_in != (input_amount if input_token == token0 else 0)
                or amount1_in != (input_amount if input_token == token1 else 0)
                or amount0_out != (output_amount if output_token == token0 else 0)
                or amount1_out != (output_amount if output_token == token1 else 0)):
            raise RpcError("inconsistent Ubeswap buy Swap event")
        if output_amount != amount or input_amount > limit:
            raise RpcError("Ubeswap buy amounts exceed the signed bounds")
    else:
        input_token, output_token = pair.base, pair.quote
        input_amount = amount0_in if input_token == token0 else amount1_in
        output_amount = amount1_out if output_token == token1 else amount0_out
        input_transfer = transfers.get(input_token)
        output_transfer = transfers.get(output_token)
        if (amount0_in != (input_amount if input_token == token0 else 0)
                or amount1_in != (input_amount if input_token == token1 else 0)
                or amount0_out != (output_amount if output_token == token0 else 0)
                or amount1_out != (output_amount if output_token == token1 else 0)):
            raise RpcError("inconsistent Ubeswap sell Swap event")
        if input_amount != amount or output_amount < limit:
            raise RpcError("Ubeswap sell amounts exceed the signed bounds")

    if (input_transfer != (sender, PAIR.pool, input_amount)
            or output_transfer != (PAIR.pool, sender, output_amount)
            or input_amount <= 0 or output_amount <= 0):
        raise RpcError("Ubeswap token transfers do not match the Pair Swap")
    return amount, input_amount if buy else output_amount


def finalized(rpc, tx_hash, expected, *, sender, base_decimals, pair=PAIR):
    """Return None while pending; unresolved evidence raises instead of implying a result."""
    if not isinstance(tx_hash, str) or not re.fullmatch(r"0x[0-9a-f]{64}", tx_hash):
        raise ValueError("invalid transaction hash")
    if not isinstance(pair, Pair) or type(base_decimals) is not int or not 0 <= base_decimals <= 77:
        raise ValueError("invalid Ubeswap pair or base-token decimals")
    if quantity(rpc("eth_chainId")) != CHAIN_ID:
        raise RpcError("wrong Celo chain")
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
        sender = address(sender)
        index = quantity(receipt["transactionIndex"])
        hashes = canonical["transactions"]
        final_check = rpc("eth_getBlockByNumber", final["number"], False)
        fields = ("chainId", "type", "nonce", "value", "gas", "maxFeePerGas", "maxPriorityFeePerGas")
        if (not isinstance(hashes, list) or index >= len(hashes) or hashes[index] != tx_hash
                or hashes.count(tx_hash) != 1
                or canonical["number"] != block or not re.fullmatch(r"0x[0-9a-f]{64}", block_hash)
                or not re.fullmatch(r"0x[0-9a-f]{64}", final["hash"])
                or (block == final["number"] and block_hash != final["hash"])
                or final_check["number"] != final["number"] or final_check["hash"] != final["hash"]
                or receipt["transactionHash"] != tx_hash or tx["hash"] != tx_hash
                or tx["blockNumber"] != block or tx["blockHash"] != block_hash
                or receipt["blockHash"] != block_hash
                or quantity(tx["transactionIndex"]) != index
                or address(expected["to"]) != ROUTER
                or any(address(row["to"]) != ROUTER or address(row["from"]) != sender
                       for row in (tx, receipt))
                or expected["chainId"] != CHAIN_ID or expected["type"] != 2 or expected["value"]
                or any(quantity(tx[key]) != expected[key] for key in fields)
                or tx.get("accessList", []) != [] or tx["input"] != expected["data"]):
            raise RpcError("Celo transaction identity mismatch")
        status = quantity(receipt["status"])
        gas = quantity(receipt["gasUsed"])
        price = quantity(receipt["effectiveGasPrice"])
        base = quantity(canonical["baseFeePerGas"])
        rate = min(base + expected["maxPriorityFeePerGas"], expected["maxFeePerGas"])
        if (status not in (0, 1) or not 21000 <= gas <= expected["gas"]
                or not price or price != rate):
            raise RpcError("invalid Celo receipt status or gas")
        logs = _events(receipt)
        if not status:
            if logs:
                raise RpcError("unexpected logs on reverted Ubeswap transaction")
            return Settlement(False, 0, 0, gas * price)
        base_atoms, quote_atoms = _amounts(tx["input"], sender, logs, base_decimals, pair)
        return Settlement(True, base_atoms, quote_atoms, gas * price)
    except (KeyError, TypeError, ValueError, AttributeError, DecodingError) as error:
        raise RpcError("invalid Celo receipt evidence") from error
