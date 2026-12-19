"""Conservative read-only evidence for a known, direct Meerkat swap."""
from web3 import Web3

from config import address
from rpc import RpcError, quantity
from .config import CHAIN_ID, PAIR, ROUTER
from .worker import binary, calldata, header, pool_address

TRANSFER = Web3.to_hex(Web3.keccak(text="Transfer(address,address,uint256)"))
SWAP = Web3.to_hex(Web3.keccak(text="Swap(address,uint256,uint256,uint256,uint256,address)"))


def topic(account):
    return "0x" + account[2:].zfill(64)


def reconcile(rpc, tx_hash, account, side, limit, deadline, pair=PAIR):
    """Return None if unavailable. Invalid or contradictory evidence raises RpcError."""
    account = address(account)
    if (len(binary(tx_hash)) != 32 or side not in ("buy", "sell") or pool_address(pair) != pair.pool
            or type(limit) is not int or not 0 < limit < 2**256
            or type(deadline) is not int or not 0 < deadline < 2**256):
        raise ValueError("invalid expected transaction")
    if quantity(rpc("eth_chainId")) != CHAIN_ID:
        raise RpcError("unexpected network")
    buy = side == "buy"
    path = [pair.quote, pair.base] if buy else [pair.base, pair.quote]
    method = "swapTokensForExactTokens" if buy else "swapExactTokensForTokens"
    expected = calldata(method, pair.amount_atomic, limit, path, account, deadline)
    receipt = rpc("eth_getTransactionReceipt", tx_hash)
    if receipt is None:
        return None
    tx = rpc("eth_getTransactionByHash", tx_hash)
    if tx is None:
        return None
    try:
        block = receipt["blockNumber"]
        height = quantity(block)
        index = quantity(receipt["transactionIndex"])
        if (tx["hash"] != tx_hash or receipt["transactionHash"] != tx_hash
                or any(tx[k] != receipt[k] for k in ("blockNumber", "blockHash", "transactionIndex"))
                or any(address(item["from"]) != account or address(item["to"]) != ROUTER
                       for item in (tx, receipt))
                or tx["input"] != expected or quantity(tx["value"]) != 0
                or quantity(tx["chainId"]) != CHAIN_ID):
            raise RpcError("transaction identity mismatch")
        finalized = rpc("eth_getBlockByNumber", "finalized", False)
        if finalized is None or quantity(finalized["number"]) < height:
            return None
        if header(rpc, finalized["number"])[0] != finalized["hash"]:
            raise RpcError("finalized block mismatch")
        digest, timestamp = header(rpc, block)
        canonical = rpc("eth_getBlockByNumber", block, False)
        if (digest != receipt["blockHash"] or canonical["hash"] != digest
                or canonical["transactions"][index] != tx_hash):
            raise RpcError("noncanonical transaction")
        gas, price = quantity(receipt["gasUsed"]), quantity(receipt["effectiveGasPrice"])
        status, logs = quantity(receipt["status"]), receipt["logs"]
        if (not 21000 <= gas <= quantity(tx["gas"]) or not price or status not in (0, 1)
                or not isinstance(logs, list)):
            raise RpcError("invalid receipt")
        if not status:
            if logs:
                raise RpcError("unexpected logs after revert")
            return dict(status="reverted", fee_wei=gas * price)
        if timestamp > deadline:
            raise RpcError("swap after deadline")
        transfers = []
        swaps = []
        previous = -1
        for log in logs:
            position = quantity(log["logIndex"])
            if (log["removed"] is not False or position <= previous or any(
                    log[k] != receipt[k] for k in ("transactionHash", "transactionIndex",
                                                  "blockNumber", "blockHash"))):
                raise RpcError("unbound or unordered event")
            previous = position
            target, topics = address(log["address"]), log["topics"]
            if target in path and topics[0] == TRANSFER:
                transfers.append((target, topics, binary(log["data"])))
            if target == pair.pool and topics[0] == SWAP:
                if topics != [SWAP, topic(ROUTER), topic(account)]:
                    raise RpcError("unexpected swap participants")
                data = binary(log["data"])
                if len(data) != 128:
                    raise RpcError("invalid swap data")
                swaps.append(tuple(int.from_bytes(data[n:n+32], "big") for n in range(0, 128, 32)))
        if len(swaps) != 1:
            raise RpcError("ambiguous swap")
        i0, i1, o0, o1 = swaps[0]
        if path[0] > path[1]:
            i0, i1, o0, o1 = i1, i0, o1, o0
        base, quote = (o1, i0) if buy else (i0, o1)
        if (i1 or o0 or base != pair.amount_atomic or not quote
                or (quote > limit if buy else quote < limit)
                or transfers != [
                    (path[0], [TRANSFER, topic(account), topic(pair.pool)], i0.to_bytes(32, "big")),
                    (path[1], [TRANSFER, topic(pair.pool), topic(account)], o1.to_bytes(32, "big")),
                ]):
            raise RpcError("unexpected swap amounts or transfers")
        return dict(status="confirmed", base_atomic=base, quote_atomic=quote, fee_wei=gas * price)
    except (KeyError, IndexError, TypeError, ValueError, AttributeError, OverflowError):
        raise RpcError("incomplete transaction evidence") from None
