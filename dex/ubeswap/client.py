"""Celo Ubeswap V2 fixed-pair quotes and unsigned swap diagnostics."""

from dataclasses import dataclass
from decimal import Decimal, localcontext
import json
from pathlib import Path
import re
from time import time

from eth_abi.exceptions import DecodingError, EncodingError
from eth_utils import get_abi_input_types, get_abi_output_types
from web3 import Web3

from config import address
from rpc import ReadOnlyRpc, RpcError, quantity, rpc_reads
from .config import (
    CHAIN_ID, DEADLINE, FACTORY, INIT_HASH, PAIR, ROUTER, SLIPPAGE_BPS, VALIDITY, WORKER_ID,
    Pair, celo_endpoint,
)


WEB3 = Web3()
ABIS = {name: json.loads((Path(__file__).parent / "abi" / f"{name}.json").read_text())
        for name in ("erc20", "factory", "pair", "router")}
CONTRACTS = {name: WEB3.eth.contract(abi=abi) for name, abi in ABIS.items()}
FUNCTIONS = {item["name"]: (name, item) for name, entries in ABIS.items()
             for item in entries if item["type"] == "function"}
ABI = {method: (get_abi_input_types(item), get_abi_output_types(item))
       for method, (_, item) in FUNCTIONS.items()}


def calldata(method, *args):
    name, _ = FUNCTIONS[method]
    values = [Web3.to_checksum_address(value) if kind == "address" else
              list(map(Web3.to_checksum_address, value)) if kind == "address[]" else value
              for kind, value in zip(ABI[method][0], args, strict=True)]
    return CONTRACTS[name].encode_abi(method, args=values)


def result(method, raw):
    outputs = ABI[method][1]
    try:
        if not isinstance(raw, str) or not re.fullmatch(r"0x(?:[0-9a-fA-F]{64})+", raw):
            raise ValueError
        data = bytes.fromhex(raw[2:])
        values = WEB3.codec.decode(outputs, data)
        if WEB3.codec.encode(outputs, values) != data:
            raise ValueError
    except (ValueError, TypeError, DecodingError, EncodingError):
        raise RpcError(f"invalid Ubeswap {method} response") from None
    return values[0] if len(values) == 1 else values


def pair_for(base, quote):
    first, second = sorted((address(base), address(quote)))
    salt = Web3.keccak(bytes.fromhex(first[2:] + second[2:]))
    digest = Web3.keccak(bytes.fromhex("ff" + FACTORY[2:]) + salt + bytes.fromhex(INIT_HASH))
    return "0x" + digest[-20:].hex()


def atomic(amount, decimals):
    if (not isinstance(amount, Decimal) or not amount.is_finite() or amount <= 0
            or type(decimals) is not int or not 0 <= decimals <= 77):
        raise ValueError("invalid amount or token decimals")
    numerator, denominator = amount.as_integer_ratio()
    units, remainder = divmod(numerator * 10**decimals, denominator)
    if remainder or not 0 < units < 2**112:
        raise ValueError("amount has unsupported precision or range")
    return units


def prices(base, quote, amount):
    if any(type(value) is not int or not 0 < value < 2**112 for value in (base, quote, amount)):
        raise ValueError("invalid reserves or amount")
    if amount >= base or base + amount >= 2**112:
        raise ValueError("insufficient base capacity")
    buy = quote * amount * 1000 // ((base - amount) * 997) + 1
    sell = amount * 997 * quote // (base * 1000 + amount * 997)
    if not sell or quote + buy >= 2**112:
        raise ValueError("insufficient quote capacity")
    return buy, sell


@dataclass(frozen=True)
class Quote:
    block: int
    anchor: str
    timestamp: int
    expires: int
    amount: int
    buy: int
    sell: int
    buy_price: Decimal
    sell_price: Decimal
    reserve_base: int
    reserve_quote: int
    base_decimals: int
    quote_decimals: int


class Ubeswap:
    worker_id = WORKER_ID

    def __init__(self, rpc=None, *, pair=PAIR, validity=VALIDITY, clock=time):
        if not isinstance(pair, Pair) or type(validity) is not int or not 1 <= validity <= 60:
            raise ValueError("expected Ubeswap Pair configuration")
        self.rpc = ReadOnlyRpc(celo_endpoint()) if rpc is None else rpc
        self.pair, self.validity = pair, validity
        self.clock = clock

    def _calls(self, block, calls):
        requests = (("eth_call", {"to": target, "data": calldata(method, *args)}, block)
                    for target, method, *args in calls)
        return tuple(result(call[1], raw) for call, raw in
                     zip(calls, rpc_reads(self.rpc, requests), strict=True))

    def _block(self, tag, anchor=None):
        block = self.rpc("eth_getBlockByNumber", tag, False)
        if (not isinstance(block, dict) or not isinstance(block.get("hash"), str)
                or not re.fullmatch(r"0x[0-9a-fA-F]{64}", block["hash"])
                or (anchor is not None and
                    (block.get("number") != tag or block["hash"].lower() != anchor.lower()))):
            raise RpcError("invalid or reorganized Celo block")
        quantity(block.get("number"))
        quantity(block.get("timestamp"))
        return block

    def connect(self):
        if quantity(self.rpc("eth_chainId")) != CHAIN_ID:
            raise RpcError("wrong Celo chain")
        return self._block("latest")

    def validate(self, block):
        """Check code presence, CREATE2, Router/Factory/pair identity and token metadata."""
        p = self.pair
        first, second = sorted((p.base, p.quote))
        if pair_for(p.base, p.quote) != p.pool:
            raise RpcError("configured Ubeswap pool does not match CREATE2")
        targets = (ROUTER, FACTORY, p.pool, p.base, p.quote)
        codes = rpc_reads(self.rpc, (("eth_getCode", target, block) for target in targets))
        for target, code in zip(targets, codes, strict=True):
            if (not isinstance(code, str) or not re.fullmatch(r"0x(?:[0-9a-fA-F]{2})+", code)
                    or not code[2:].strip("0")):
                raise RpcError(f"missing code at {target}")
        router_factory, factory_pair, code_hash, pair_factory, token0, token1, reserves, base_scale, quote_scale = (
            self._calls(block, (
                (ROUTER, "factory"), (FACTORY, "getPair", p.base, p.quote), (FACTORY, "pairCodeHash"),
                (p.pool, "factory"), (p.pool, "token0"), (p.pool, "token1"), (p.pool, "getReserves"),
                (p.base, "decimals"), (p.quote, "decimals"),
            )))
        if (router_factory, factory_pair, code_hash.hex(), pair_factory) != (
                FACTORY, p.pool, INIT_HASH, FACTORY):
            raise RpcError("unexpected Ubeswap Router, Factory, pair or pair-code hash")
        if (token0, token1) != (first, second):
            raise RpcError("unexpected Ubeswap pair tokens")
        if any(type(scale) is not int or not 0 <= scale <= 77 for scale in (base_scale, quote_scale)):
            raise RpcError("invalid Ubeswap token decimals")
        reserve0, reserve1, _ = reserves
        base_reserve, quote_reserve = (
            (reserve0, reserve1) if p.base == first else (reserve1, reserve0)
        )
        return base_reserve, quote_reserve, base_scale, quote_scale

    def _check(self, quote):
        self._block(hex(quote.block), quote.anchor)
        if not quote.timestamp <= self.clock() < quote.expires:
            raise RpcError("reorganized or expired Ubeswap quote")

    def quote(self):
        p = self.pair
        head = self.connect()
        block = head["number"]
        number = quantity(block)
        stamp = int(self.clock())
        if not 0 <= stamp - quantity(head["timestamp"]) < self.validity:
            raise RpcError("invalid or stale Celo head")
        base, stable, base_scale, quote_scale = self.validate(block)
        amount = atomic(p.amount, base_scale)
        try:
            buy, sell = prices(base, stable, amount)
        except ValueError:
            raise RpcError("invalid Ubeswap liquidity or trade amount") from None
        paths = self._calls(block, (
            (ROUTER, "getAmountsIn", amount, [p.quote, p.base]),
            (ROUTER, "getAmountsOut", amount, [p.base, p.quote]),
        ))
        if paths != ((buy, amount), (amount, sell)):
            raise RpcError("Ubeswap Router price mismatch")
        with localcontext() as context:
            context.prec = max(50, base_scale + quote_scale + 20)
            unit_ratio = Decimal(10**base_scale) / Decimal(10**quote_scale)
            buy_price = Decimal(buy) * unit_ratio / Decimal(amount)
            sell_price = Decimal(sell) * unit_ratio / Decimal(amount)
        quote = Quote(number, head["hash"], stamp, stamp + self.validity, amount, buy, sell,
                      buy_price, sell_price, base, stable, base_scale, quote_scale)
        self._check(quote)
        return quote

    def prepare(self, side, wallet, *, bps=SLIPPAGE_BPS, ttl=DEADLINE):
        """Simulate and return one unsigned type-2 ERC-20 swap; never signs or broadcasts."""
        wallet = address(wallet)
        if side not in ("BUY", "SELL") or int(wallet, 16) == 0:
            raise ValueError("invalid side or sender")
        if type(bps) is not int or not 0 <= bps < 10000 or type(ttl) is not int or ttl <= 0:
            raise ValueError("invalid slippage or deadline")
        quote = self.quote()
        deadline = quote.timestamp + ttl
        if side == "BUY":
            method, token_in = "swapTokensForExactTokens", self.pair.quote
            path = [self.pair.quote, self.pair.base]
            limit = quote.buy * (10000 + bps) // 10000
            required, expected = limit, (quote.buy, quote.amount)
            arguments = (quote.amount, limit, path, wallet, deadline)
        else:
            method, token_in = "swapExactTokensForTokens", self.pair.base
            path = [self.pair.base, self.pair.quote]
            limit = (quote.sell * (10000 - bps) + 9999) // 10000
            required, expected = quote.amount, (quote.amount, quote.sell)
            arguments = (quote.amount, limit, path, wallet, deadline)

        block = hex(quote.block)
        balance, allowance = self._calls(block, (
            (token_in, "balanceOf", wallet), (token_in, "allowance", wallet, ROUTER),
        ))
        if balance < required or allowance < required:
            raise RpcError("insufficient token balance or Router allowance")
        nonce = quantity(self.rpc("eth_getTransactionCount", wallet, "pending"))
        if nonce != quantity(self.rpc("eth_getTransactionCount", wallet, block)):
            raise RpcError("unresolved Celo nonce")

        data = calldata(method, *arguments)
        head = self._block(block, quote.anchor)
        base_fee = quantity(head.get("baseFeePerGas"))
        gas_price = quantity(self.rpc("eth_gasPrice"))
        tip = gas_price - base_fee
        if base_fee <= 0 or tip <= 0:
            raise RpcError("no usable Celo EIP-1559 fee estimate")
        max_fee = 2 * base_fee + tip
        if max_fee >= 2**256 or nonce >= 2**64 - 1 or deadline >= 2**256:
            raise RpcError("Celo transaction parameter out of range")
        call = {
            "from": Web3.to_checksum_address(wallet),
            "to": Web3.to_checksum_address(ROUTER),
            "data": data,
            "value": "0x0",
            "maxFeePerGas": hex(max_fee),
            "maxPriorityFeePerGas": hex(tip),
        }
        if result(method, self.rpc("eth_call", call, block)) != expected:
            raise RpcError("unexpected Ubeswap swap simulation")
        gas = quantity(self.rpc("eth_estimateGas", call, block))
        gas_limit = quantity(head.get("gasLimit"))
        if not 21000 <= gas <= gas_limit < 2**64:
            raise RpcError("impossible Celo gas estimate or block limit")
        if quantity(self.rpc("eth_getBalance", wallet, block)) < gas * max_fee:
            raise RpcError("insufficient CELO for the maximum network fee")
        self._check(quote)
        if self.clock() >= deadline:
            raise RpcError("expired Celo transaction deadline")
        return {
            "to": Web3.to_checksum_address(ROUTER),
            "value": 0,
            "data": data,
            "chainId": CHAIN_ID,
            "nonce": nonce,
            "type": 2,
            "gas": gas,
            "maxFeePerGas": max_fee,
            "maxPriorityFeePerGas": tip,
        }
