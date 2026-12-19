"""Owner-run, read-only interface checks. Never returns an executable quote."""
import json
import os
import re
from time import time

from eth_abi.exceptions import DecodingError
from web3 import Web3

from rpc import ReadOnlyRpc, RpcError, quantity, rpc_reads
from .config import CHAIN_ID, FACTORY, PAIR, ROUTER, RPC_URL


def binary(raw):
    if not isinstance(raw, str) or not re.fullmatch(r"0x(?:[a-fA-F0-9]{2})+", raw):
        raise RpcError("empty or malformed contract data")
    return bytes.fromhex(raw[2:])


def header(rpc, block):
    data = rpc("eth_getBlockByNumber", block, False)
    if not isinstance(data, dict) or data.get("number") != block:
        raise RpcError("wrong block")
    digest = binary(data.get("hash"))
    if len(digest) != 32 or not any(digest):
        raise RpcError("invalid block hash")
    return data["hash"], quantity(data.get("timestamp"))


def read_contracts(rpc, block, calls):
    codec = Web3().codec
    requests = []
    for target, signature, _, *args in calls:
        selector = Web3.keccak(text=signature)[:4]
        payload = selector + codec.encode(["address"] * len(args), args)
        requests.append(("eth_call", {"to": target, "data": "0x" + payload.hex()}, block))
    values = []
    for (_, signature, types, *_), raw in zip(calls, rpc_reads(rpc, requests), strict=True):
        result = binary(raw)
        try:
            decoded = codec.decode(types, result)
        except DecodingError:
            raise RpcError(f"invalid {signature} response") from None
        if codec.encode(types, decoded) != result:
            raise RpcError(f"noncanonical {signature} response")
        values.append(decoded[0] if len(types) == 1 else decoded)
    return values


def inspect_pool(rpc, pair=PAIR, *, clock=time):
    if not pair.enabled:
        raise RpcError("inspection disabled")
    if quantity(rpc("eth_chainId")) != CHAIN_ID:
        raise RpcError("unexpected network")
    block = rpc("eth_blockNumber")
    if not quantity(block):
        raise RpcError("invalid height")
    anchor, timestamp = header(rpc, block)
    # Diagnostic freshness bound only. No quote validity is inferred.
    if not 0 <= clock() - timestamp <= 60:
        raise RpcError("stale or future block")
    targets = dict(router=ROUTER, factory=FACTORY, pool=pair.pool, base=pair.base, quote=pair.quote)
    codes = rpc_reads(rpc, (("eth_getCode", target, block) for target in targets.values()))
    hashes = {}
    for name, raw in zip(targets, codes, strict=True):
        code = binary(raw)
        if not any(code):
            raise RpcError(f"empty {name} code")
        hashes[name] = "0x" + Web3.keccak(code).hex()

    router_factory, factory, pool, first, second, base_dp, quote_dp = read_contracts(rpc, block, (
        (ROUTER, "factory()", ["address"]),
        (pair.pool, "factory()", ["address"]),
        (FACTORY, "getPair(address,address)", ["address"], pair.base, pair.quote),
        (pair.pool, "token0()", ["address"]),
        (pair.pool, "token1()", ["address"]),
        (pair.base, "decimals()", ["uint8"]),
        (pair.quote, "decimals()", ["uint8"]),
    ))
    if (router_factory, factory, pool) != (FACTORY, FACTORY, pair.pool):
        raise RpcError("router, factory or pool mismatch")
    if [first, second] != sorted((pair.base, pair.quote)):
        raise RpcError("unexpected pool tokens")
    if (base_dp, quote_dp) != (pair.base_decimals, pair.quote_decimals):
        raise RpcError("token precision mismatch")

    (r0, r1, updated), = read_contracts(rpc, block, (
        (pool, "getReserves()", ["uint112", "uint112", "uint32"]),
    ))
    base, quote = (r0, r1) if first == pair.base else (r1, r0)
    if not quote or not pair.amount_atomic < base < 2**112 - pair.amount_atomic:
        raise RpcError("insufficient or overflowing reserves")
    fee, = read_contracts(rpc, block, ((pool, "swapFee()", ["uint256"]),))
    if header(rpc, block) != (anchor, timestamp) or not 0 <= clock() - timestamp <= 60:
        raise RpcError("block changed or expired")
    return dict(status="observations_only", chain_id=CHAIN_ID, height=quantity(block),
                block_hash=anchor, block_time=timestamp, contracts=targets, runtime_keccak=hashes,
                token0=first, token1=second, base_decimals=base_dp, quote_decimals=quote_dp,
                market=f"{pair.base_symbol}/{pair.quote_symbol}", amount_atomic=str(pair.amount_atomic),
                reserve_base=str(base), reserve_quote=str(quote), reserve_time32=updated,
                swap_fee_raw=str(fee))


if __name__ == "__main__":
    try:
        result = inspect_pool(ReadOnlyRpc(os.getenv("CRONOS_RPC_URL", RPC_URL)))
    except (RpcError, ValueError, TimeoutError, OSError) as exc:
        raise SystemExit(f"Inspection stopped ({type(exc).__name__}): {exc}" if isinstance(exc, RpcError)
                         else "Inspection stopped. Check endpoint and connectivity.") from None
    print(json.dumps(result, indent=2))
