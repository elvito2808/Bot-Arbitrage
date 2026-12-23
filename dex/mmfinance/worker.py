"""Owner-run, read-only interface checks. Never returns an executable quote."""
import json
from decimal import Decimal, localcontext
from pathlib import Path
import os
import re
from time import time

from eth_abi.exceptions import DecodingError
from web3 import Web3

from rpc import ReadOnlyRpc, RpcError, quantity, rpc_reads
from config import address
from .config import (CHAIN_ID, DEADLINE, FACTORY, INIT_HASH, PAIR, ROUTER, RPC_URL,
                     SLIPPAGE_BPS, USDC, VALIDITY, WCRO, WORKER_ID)

ABI = json.loads(Path(__file__).with_name("abi.json").read_text())
CODEC = Web3().codec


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


def calldata(method, *args):
    inputs, _ = ABI[method]
    signature = f"{method}({','.join(inputs)})"
    selector = Web3.keccak(text=signature)[:4]
    return "0x" + (selector + CODEC.encode(inputs, args)).hex()


def decode(method, raw):
    types = ABI[method][1]
    result = binary(raw)
    try:
        decoded = CODEC.decode(types, result)
    except DecodingError:
        raise RpcError(f"invalid {method} response") from None
    if CODEC.encode(types, decoded) != result:
        raise RpcError(f"noncanonical {method} response")
    return decoded[0] if len(types) == 1 else decoded


def read_contracts(rpc, block, calls):
    requests = [("eth_call", {"to": target, "data": calldata(method, *args)}, block)
                for target, method, *args in calls]
    return [decode(call[1], raw) for call, raw in zip(calls, rpc_reads(rpc, requests), strict=True)]


def pool_address(pair):
    first, second = sorted((pair.base, pair.quote))
    salt = Web3.keccak(hexstr=first[2:] + second[2:])
    digest = Web3.keccak(b"\xff" + bytes.fromhex(FACTORY[2:]) + salt + INIT_HASH)
    return "0x" + digest.hex()[-40:]


def inspect_pool(rpc, pair=PAIR, *, clock=time):
    if not pair.enabled:
        raise RpcError("inspection disabled")
    if pool_address(pair) != pair.pool:
        raise RpcError("Router CREATE2 pool mismatch")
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
        (ROUTER, "factory"),
        (pair.pool, "factory"),
        (FACTORY, "getPair", pair.base, pair.quote),
        (pair.pool, "token0"),
        (pair.pool, "token1"),
        (pair.base, "decimals"),
        (pair.quote, "decimals"),
    ))
    if (router_factory, factory, pool) != (FACTORY, FACTORY, pair.pool):
        raise RpcError("router, factory or pool mismatch")
    if [first, second] != sorted((pair.base, pair.quote)):
        raise RpcError("unexpected pool tokens")
    if (base_dp, quote_dp) != (pair.base_decimals, pair.quote_decimals):
        raise RpcError("token precision mismatch")

    (r0, r1, updated), = read_contracts(rpc, block, (
        (pool, "getReserves"),
    ))
    base, quote = (r0, r1) if first == pair.base else (r1, r0)
    if not quote or not pair.amount_atomic < base < 2**112 - pair.amount_atomic:
        raise RpcError("insufficient or overflowing reserves")
    fee, wrapped, init, reward = read_contracts(rpc, block, (
        (pool, "swapFee"), (ROUTER, "WETH"), (FACTORY, "INIT_CODE_HASH"), (ROUTER, "swapFeeReward"),
    ))
    if wrapped != WCRO or init != INIT_HASH or not 1 <= fee <= 1000:
        raise RpcError("unexpected deployment or fee")
    if USDC in (pair.base, pair.quote) and read_contracts(rpc, block, [(USDC, "stopped")])[0]:
        raise RpcError("USDC transfers paused")
    if header(rpc, block) != (anchor, timestamp) or not 0 <= clock() - timestamp <= 60:
        raise RpcError("block changed or expired")
    return dict(status="observations_only", chain_id=CHAIN_ID, height=quantity(block),
                block_hash=anchor, block_time=timestamp, contracts=targets, runtime_keccak=hashes,
                token0=first, token1=second, base_decimals=base_dp, quote_decimals=quote_dp,
                market=f"{pair.base_symbol}/{pair.quote_symbol}", amount_atomic=str(pair.amount_atomic),
                reserve_base=str(base), reserve_quote=str(quote), reserve_time32=updated,
                swap_fee_raw=str(fee), reward_contract=reward)


def amounts(base, quote, size, fee):
    """MeerkatLibrary.getAmountIn and getAmountOut in atomic units."""
    if (any(type(x) is not int for x in (base, quote, size, fee))
            or not 1 <= fee <= 1000 or not 0 < size < base
            or base + size >= 2**112 or not 0 < quote < 2**112):
        raise RpcError("invalid reserves, volume or fee")
    net = 10000 - fee
    buy = quote * size * 10000 // ((base - size) * net) + 1
    sell = size * net * quote // (base * 10000 + size * net)
    if not sell or quote + buy >= 2**112:
        raise RpcError("zero output or reserve overflow")
    return buy, sell


def display(pair, buy, sell):
    with localcontext() as ctx:
        ctx.prec = 80
        size = Decimal(pair.amount_atomic).scaleb(-pair.base_decimals)
        cost, revenue = (Decimal(x).scaleb(-pair.quote_decimals) for x in (buy, sell))
        return dict(amount=format(size, "f"), buy_cost=format(cost, "f"),
                    sell_revenue=format(revenue, "f"), buy_price=str(cost / size),
                    sell_price=str(revenue / size))


def simulate(rpc, block, account, token, required, method, data, expected, gas_price, nonce):
    balance, allowance = read_contracts(rpc, block, (
        (token, "balanceOf", account), (token, "allowance", account, ROUTER),
    ))
    if balance < required or allowance < required:
        return dict(status="insufficient_funds_or_allowance", balance=str(balance),
                    allowance=str(allowance), required=str(required))
    tx = {"from": account, "to": ROUTER, "value": "0x0", "data": data, "gasPrice": hex(gas_price)}
    if decode(method, rpc("eth_call", tx, block)) != expected:
        raise RpcError("simulation disagrees with quote")
    gas = quantity(rpc("eth_estimateGas", tx, block))
    if gas < 21000:
        raise RpcError("invalid gas estimate")
    cost = gas * gas_price
    if quantity(rpc("eth_getBalance", account, block)) < cost:
        raise RpcError("insufficient native CRO for estimated gas")
    return dict(status="simulated_only", estimated_fee_wei=str(cost),
                unsigned=dict(tx, chainId=hex(CHAIN_ID), nonce=hex(nonce), gas=hex(gas)))


def qualify(rpc, pair=PAIR, *, account=None, clock=time, validity=VALIDITY):
    """One block, two mutually exclusive alternatives. No signing or broadcast."""
    if account is not None:
        account = address(account)
        if account in {pair.pool, pair.base, pair.quote, ROUTER, FACTORY, "0x" + "0" * 40}:
            raise ValueError("invalid diagnostic account")
    observed = inspect_pool(rpc, pair, clock=clock)
    block = hex(observed["height"])
    start = clock()
    if type(validity) is not int or not 1 <= validity <= 60:
        raise ValueError("Invalid quote validity")
    expires = min(start, observed["block_time"]) + validity
    deadline = int(start) + DEADLINE

    def check_time():
        if not start <= clock() < expires:
            raise RpcError("expired quote or clock rollback")

    check_time()
    size = pair.amount_atomic
    fee = int(observed["swap_fee_raw"])
    buy, sell = amounts(int(observed["reserve_base"]), int(observed["reserve_quote"]), size, fee)
    incoming, outgoing = [pair.quote, pair.base], [pair.base, pair.quote]
    reference = read_contracts(rpc, block, (
        (ROUTER, "getAmountsIn", size, incoming),
        (ROUTER, "getAmountsOut", size, outgoing),
    ))
    if reference != [(buy, size), (size, sell)]:
        raise RpcError("Router amounts disagree with reserves")
    check_time()
    result = dict(observed, worker=WORKER_ID, status="diagnostic_quote", received_at=start,
                  expires_at=expires, fee_bps=fee, **display(pair, buy, sell))
    if account:
        price = quantity(rpc("eth_gasPrice"))
        nonce = quantity(rpc("eth_getTransactionCount", account, block))
        if not price:
            raise RpcError("invalid gas price")
        maximum = buy * (10000 + SLIPPAGE_BPS) // 10000
        minimum = (sell * (10000 - SLIPPAGE_BPS) + 9999) // 10000
        for side, method, path, limit, required, expected in (
            ("buy", "swapTokensForExactTokens", incoming, maximum, maximum, (buy, size)),
            ("sell", "swapExactTokensForTokens", outgoing, minimum, size, (size, sell)),
        ):
            check_time()
            data = calldata(method, size, limit, path, account, deadline)
            result[side] = dict(limit_atomic=str(limit), deadline=deadline, calldata=data,
                                **simulate(rpc, block, account, path[0], required, method,
                                           data, expected, price, nonce))
    if header(rpc, block) != (observed["block_hash"], observed["block_time"]):
        raise RpcError("quote block reorganized")
    check_time()
    return result


if __name__ == "__main__":
    try:
        result = qualify(ReadOnlyRpc(os.getenv("CRONOS_RPC_URL", RPC_URL)),
                         account=os.getenv("MMFINANCE_PUBLIC_ADDRESS"))
    except (RpcError, ValueError, TimeoutError, OSError) as exc:
        raise SystemExit(f"Inspection stopped ({type(exc).__name__}): {exc}" if isinstance(exc, RpcError)
                         else "Inspection stopped. Check endpoint and public address.") from None
    print(json.dumps(result, indent=2))
