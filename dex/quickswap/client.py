"""Direct V2 quotes, wallet reads and unsigned swap preflight."""
from dataclasses import dataclass, replace
from decimal import Decimal
import json
from pathlib import Path
import re
from time import time

from eth_abi.exceptions import DecodingError, EncodingError
from eth_utils import get_abi_input_types, get_abi_output_types
from web3 import Web3

from config import address
from rpc import ReadOnlyRpc, RpcError, quantity, rpc_reads
from network_read import TransportError
from .config import (
    CHAIN_ID, DEADLINE, FACTORY, INIT_HASH, PAIR, PRAGUE_BLOCK, ROUTER, RPC_URL,
    SLIPPAGE_BPS, VALIDITY, WORKER_ID, Pair,
)

WEB3 = Web3()
ABIS = {name: json.loads((Path(__file__).parent / "abi" / f"{name}.json").read_text())
        for name in ("erc20", "factory", "pair", "router")}
CONTRACTS = {name: WEB3.eth.contract(abi=abi) for name, abi in ABIS.items()}
FUNCTIONS = {item["name"]: (name, item) for name, entries in ABIS.items()
             for item in entries if item["type"] == "function"}
ABI = {method: (get_abi_input_types(item), get_abi_output_types(item))
       for method, (_, item) in FUNCTIONS.items()}
SWAP = ABI["swapTokensForExactTokens"][0]


def calldata(method, *args, target=None):
    name, _ = FUNCTIONS[method]
    if method == "factory":
        name = "router" if target == ROUTER else "pair"
    values = [Web3.to_checksum_address(v) if t == "address" else
              list(map(Web3.to_checksum_address, v)) if t == "address[]" else v
              for t, v in zip(ABI[method][0], args, strict=True)]
    return CONTRACTS[name].encode_abi(method, args=values)


def result(method, raw):
    types = ABI[method][1]
    try:
        if not isinstance(raw, str) or not re.fullmatch(r"0x(?:[0-9a-fA-F]{64})+", raw):
            raise ValueError
        data = bytes.fromhex(raw[2:])
        values = WEB3.codec.decode(types, data)
        if WEB3.codec.encode(types, values) != data:
            raise ValueError
    except (ValueError, TypeError, DecodingError, EncodingError):
        raise RpcError(f"invalid QuickSwap {method} response") from None
    return values[0] if len(values) == 1 else values


def pair_for(base, quote):
    first, second = sorted((address(base), address(quote)))
    salt = Web3.keccak(hexstr=first + second[2:])
    digest = Web3.keccak(bytes.fromhex("ff" + FACTORY[2:]) + salt + bytes.fromhex(INIT_HASH))
    return "0x" + digest[-20:].hex()


def prices(base, quote, amount):
    """Atomic BUY cost and SELL proceeds including the pair's 3/1000 fee."""
    if any(type(n) is not int or not 0 < n < 2**112 for n in (base, quote, amount)):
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
    router_matched: bool = True
    cached_fallback: bool = False


def minimum_gas(data, block):
    """Type 2 contract call with empty access list, EIP-2028 and EIP-7623."""
    payload = bytes.fromhex(data[2:])
    zeros = payload.count(0)
    tokens = zeros + 4 * (len(payload) - zeros)
    return 21_000 + tokens * (10 if block >= PRAGUE_BLOCK else 4)


class QuickSwap:
    worker_id = WORKER_ID

    def __init__(self, rpc=None, *, pair=PAIR, validity=VALIDITY, clock=time):
        if not isinstance(pair, Pair) or type(validity) is not int or not 1 <= validity <= 60:
            raise ValueError("Invalid QuickSwap configuration")
        self.pair, self.validity = pair, validity
        self.rpc = ReadOnlyRpc(RPC_URL) if rpc is None else rpc
        self.clock = clock
        self.validated = False
        self.disconnected = False
        self.cached = None
        self._validated_pair = None

    def _calls(self, block, calls):
        requests = (("eth_call", {"to": target, "data": calldata(name, *args, target=target)}, block)
                    for target, name, *args in calls)
        return tuple(result(call[1], raw) for call, raw in
                     zip(calls, rpc_reads(self.rpc, requests), strict=True))

    def _block(self, tag, anchor=None):
        block = self.rpc("eth_getBlockByNumber", tag, False)
        if (not isinstance(block, dict) or not isinstance(block.get("hash"), str)
                or not re.fullmatch("0x[0-9a-fA-F]{64}", block["hash"])
                or (anchor is not None and (block.get("number") != tag or block["hash"] != anchor))):
            raise RpcError("invalid or reorganized block")
        quantity(block.get("number"))
        return block

    def _check(self, q):
        self._block(hex(q.block), q.anchor)
        self._require_fresh(q)

    def _require_fresh(self, q):
        if not q.timestamp <= self.clock() < q.expires:
            raise RpcError("expired QuickSwap quote")

    def connect(self):
        if quantity(self.rpc("eth_chainId")) != CHAIN_ID:
            raise RpcError("wrong chain")
        return self._block("latest")

    def code_hashes(self, block):
        """Hash the actual RPC runtime code of the five reviewed contracts."""
        targets = (ROUTER, FACTORY, self.pair.pool, self.pair.base, self.pair.quote)
        codes = rpc_reads(self.rpc, (("eth_getCode", t, block) for t in targets))
        hashes = {}
        for target, code in zip(targets, codes, strict=True):
            if (not isinstance(code, str) or not re.fullmatch(r"0x(?:[0-9a-fA-F]{2})+", code)
                    or not code[2:].strip("0")):
                raise RpcError(f"missing code at {target}")
            hashes[target] = bytes(Web3.keccak(hexstr=code)).hex()
        return hashes

    def validate(self, block):
        """Check the selected deployment relationships and read its ordered reserves."""
        p = self.pair
        first, second = sorted((p.base, p.quote))
        self.code_hashes(block)
        *identity, reserves = self._calls(block, (
            (ROUTER, "factory"), (FACTORY, "getPair", p.base, p.quote),
            (p.pool, "factory"), (p.pool, "token0"), (p.pool, "token1"),
            (p.base, "decimals"), (p.quote, "decimals"), (p.pool, "getReserves"),
        ))
        if identity != [FACTORY, p.pool, FACTORY, first, second, p.base_decimals, p.quote_decimals]:
            raise RpcError("unexpected deployment or token metadata")
        a, b, _ = reserves
        return (a, b) if first == p.base else (b, a)

    def quote(self):
        """Full independent qualification for diagnostics and standalone execution."""
        p = self.pair
        if pair_for(p.base, p.quote) != p.pool:
            raise RpcError("CREATE2 pool mismatch")
        return self._quote_head(self.connect(), qualify=True)

    def _quote_head(self, head, *, qualify):
        p = self.pair
        block = head["number"]
        number = quantity(block)
        stamp = int(self.clock())
        block_time = quantity(head.get("timestamp"))
        if not 0 <= stamp - block_time < self.validity:
            raise RpcError("invalid or stale head")
        if qualify:
            base, quote = self.validate(block)
        else:
            a, b, _ = self._calls(block, ((p.pool, "getReserves"),))[0]
            base, quote = (a, b) if p.base < p.quote else (b, a)
        if not base or not quote:
            raise RpcError("zero liquidity")
        buy, sell = prices(base, quote, p.amount)
        if qualify:
            paths = self._calls(block, (
                (ROUTER, "getAmountsIn", p.amount, [p.quote, p.base]),
                (ROUTER, "getAmountsOut", p.amount, [p.base, p.quote]),
            ))
            if paths != ((buy, p.amount), (p.amount, sell)):
                raise RpcError("Router price mismatch")
        unit = Decimal(10**p.base_decimals) / (p.amount * 10**p.quote_decimals)
        q = Quote(number, head["hash"], stamp, block_time + self.validity, p.amount,
                  buy, sell, buy * unit, sell * unit, base, quote, router_matched=qualify)
        self._check(q)
        return q

    def observe_market(self):
        """Managed cycle: qualify once, read reserves at an anchored fresh block.

        Like NetSwap, reconnect only after transport failure and retain only an
        unexpired last successful observation. Invalid identity, changed block,
        bad reserves or other non-transport errors never authorize fallback.
        Standalone quote()/prepare() keep full qualification.
        """
        if self._validated_pair != self.pair:
            self.validated = False
            self.cached = None
        try:
            if not self.validated:
                q = self.quote()
                self.validated = True
                self._validated_pair = self.pair
            else:
                head = self.connect() if self.disconnected else self._block("latest")
                q = self._quote_head(head, qualify=False)
        except TransportError:
            self.disconnected = True
            if (self.validated and self.cached is not None
                    and self._validated_pair == self.pair
                    and self.cached.amount == self.pair.amount
                    and self.cached.timestamp <= self.clock() < self.cached.expires):
                return replace(self.cached, cached_fallback=True)
            raise
        except (RpcError, ValueError):
            self.cached = None
            self.validated = False
            raise
        self.disconnected = False
        self.cached = q
        return q

    def prepare(self, side, wallet, *, bps=SLIPPAGE_BPS, ttl=DEADLINE):
        """Requote and simulate one unsigned type-2 swap for the caller's address."""
        wallet = address(wallet)
        if side not in ("BUY", "SELL") or int(wallet, 16) == 0:
            raise ValueError("invalid side or sender")
        if type(bps) is not int or not 0 <= bps < 10000 or type(ttl) is not int or ttl <= 0:
            raise ValueError("invalid slippage or deadline")
        return self._prepare(side, wallet, self.quote(), bps=bps, ttl=ttl,
                             gas_multiplier=2, fee_cap=None, reserve=0)

    def _prepare(self, side, wallet, q, *, bps, ttl, gas_multiplier, fee_cap, reserve):
        """Use exactly the internally observed quote, not a second repricing."""
        wallet = address(wallet)
        if side not in ("BUY", "SELL") or int(wallet, 16) == 0:
            raise ValueError("invalid side or sender")
        if type(bps) is not int or not 0 <= bps < 10000 or type(ttl) is not int or ttl <= 0:
            raise ValueError("invalid slippage or deadline")
        if (type(gas_multiplier) is not int or not 1 <= gas_multiplier <= 10
                or type(reserve) is not int or not 0 <= reserve < 2**256
                or (fee_cap is not None and (type(fee_cap) is not int or not 0 < fee_cap < 2**256))):
            raise ValueError("invalid native fee limits")
        block = hex(q.block)
        deadline = q.timestamp + ttl
        if side == "BUY":
            method = "swapTokensForExactTokens"
            path = [self.pair.quote, self.pair.base]
            limit = required = q.buy * (10000 + bps) // 10000
            expected = (q.buy, q.amount)
        else:
            method = "swapExactTokensForTokens"
            path = [self.pair.base, self.pair.quote]
            limit = (q.sell * (10000 - bps) + 9999) // 10000
            required = q.amount
            expected = (q.amount, q.sell)
        balance, allowance = self._calls(block, (
            (path[0], "balanceOf", wallet), (path[0], "allowance", wallet, ROUTER),
        ))
        if balance < required or allowance < required:
            raise RpcError("insufficient token balance or allowance")
        nonce = quantity(self.rpc("eth_getTransactionCount", wallet, "pending"))
        if nonce != quantity(self.rpc("eth_getTransactionCount", wallet, block)):
            raise RpcError("unresolved nonce")
        head = self._block(block, q.anchor)
        base = quantity(head.get("baseFeePerGas"))
        tip = quantity(self.rpc("eth_gasPrice")) - base
        if tip <= 0 or base <= 0:
            raise RpcError("no usable type-2 fee estimate")
        cap = gas_multiplier * base + tip
        if cap >= 2**256 or nonce >= 2**64 - 1 or deadline >= 2**256:
            raise RpcError("transaction parameter out of range")
        data = calldata(method, q.amount, limit, path, wallet, deadline)
        call = {"from": wallet, "to": ROUTER, "data": data, "value": "0x0",
                "maxFeePerGas": hex(cap), "maxPriorityFeePerGas": hex(tip)}
        if result(method, self.rpc("eth_call", call, block)) != expected:
            raise RpcError("unexpected swap simulation")
        gas = quantity(self.rpc("eth_estimateGas", call, block))
        if not minimum_gas(data, q.block) <= gas <= quantity(head.get("gasLimit")) < 2**64:
            raise RpcError("impossible gas estimate or block limit")
        maximum = gas * cap
        if fee_cap is not None and maximum > fee_cap:
            raise RpcError("POL transaction fee exceeds cap")
        native = quantity(self.rpc("eth_getBalance", wallet, block))
        if not maximum + reserve <= native < 2**256:
            raise RpcError("insufficient or invalid POL after network fee and reserve")
        self._check(q)
        if self.clock() >= deadline:
            raise RpcError("expired deadline")
        return {"to": Web3.to_checksum_address(ROUTER), "value": 0, "data": data,
                "chainId": CHAIN_ID, "nonce": nonce, "type": 2, "gas": gas,
                "maxFeePerGas": cap, "maxPriorityFeePerGas": tip}
