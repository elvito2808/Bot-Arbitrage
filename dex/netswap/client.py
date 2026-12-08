"""Fixed-route source-derived quoting, with independently pinned deployed code."""

from dataclasses import dataclass
from decimal import Decimal
import json
from pathlib import Path
import re
from time import monotonic, time

from Crypto.Hash import keccak
from eth_abi import decode, encode
from eth_abi.exceptions import DecodingError, EncodingError

from dex.saucerswap.client import ceil_div
from dex.saucerswap.config import address
from dex.saucerswap.evidence import runtime_hash
from dex.saucerswap.rpc import ReadOnlyRpc, RpcError, quantity

from .config import CHAIN_ID, FACTORY, METIS, M_USDT, NATIVE_SCALE, ROUTER, STABLE_SCALE, Settings, native_units

ABI = json.loads((Path(__file__).parent / "abi" / "exchange.json").read_text())


def calldata(method, *args):
    inputs, _ = ABI[method]
    signature = f"{method}({','.join(inputs)})".encode()
    return keccak.new(digest_bits=256, data=signature).digest()[:4] + encode(inputs, args)


@dataclass(frozen=True)
class Balances:
    native: int
    stable: int
    allowance: int


@dataclass(frozen=True)
class Quote:
    amount: int
    buy: int
    sell: int
    native_reserve: int
    stable_reserve: int
    fee_rate: int
    block: str
    block_hash: str
    received: float
    expires: float

    def stable_fee(self, wei):
        return ceil_div(wei * self.stable_reserve, self.native_reserve)

    @property
    def buy_price(self):
        return (Decimal(self.buy) / STABLE_SCALE) / (Decimal(self.amount) / NATIVE_SCALE)

    @property
    def sell_price(self):
        return (Decimal(self.sell) / STABLE_SCALE) / (Decimal(self.amount) / NATIVE_SCALE)


@dataclass(frozen=True)
class Intent:
    operation: str
    target: str
    data: bytes
    value: int
    limit: int
    deadline: int


class NetSwap:
    def __init__(self, rpc: ReadOnlyRpc, deployment, settings=Settings(), *,
                 clock=monotonic, wall_clock=time, logger=None):
        self.rpc, self.deployment, self.settings = rpc, deployment, settings
        self.clock, self.wall_clock, self.logger = clock, wall_clock, logger

    def connect(self):
        self._chain()
        if self.logger:
            self.logger.info("Metis Andromeda RPC connected; chain %s", CHAIN_ID)

    def _chain(self):
        if quantity(self.rpc("eth_chainId")) != CHAIN_ID:
            raise RpcError("unexpected Metis chain")

    def _call(self, target, block, method, *args):
        try:
            raw = self.rpc("eth_call", {"to": target, "data": "0x" + calldata(method, *args).hex()}, block)
            if not isinstance(raw, str) or not re.fullmatch(r"0x(?:[0-9a-fA-F]{2})+", raw):
                raise ValueError
            result = bytes.fromhex(raw[2:])
            outputs = ABI[method][1]
            values = decode(outputs, result)
            if encode(outputs, values) != result:
                raise ValueError
        except (ValueError, TypeError, DecodingError, EncodingError):
            raise RpcError(f"invalid NetSwap {method} response") from None
        return values[0] if len(values) == 1 else values

    def _head(self):
        block = self.rpc("eth_blockNumber")
        quantity(block)
        return block, self._hash(block)

    def _hash(self, block):
        header = self.rpc("eth_getBlockByNumber", block, False)
        if (not isinstance(header, dict) or header.get("number") != block
                or not isinstance(header.get("hash"), str)
                or not re.fullmatch(r"0x[0-9a-f]{64}", header["hash"])):
            raise RpcError("invalid canonical block header")
        return header["hash"]

    def balances(self, account, block=None):
        account = address(account)
        block, block_hash = self._head() if block is None else (block, self._hash(block))
        balances = Balances(quantity(self.rpc("eth_getBalance", account, block)),
                            self._call(M_USDT, block, "balanceOf", account),
                            self._call(M_USDT, block, "allowance", account, ROUTER))
        if self._hash(block) != block_hash:
            raise RpcError("balance block reorganized")
        return balances

    def quote(self):
        if not self.settings.enabled or self.deployment is None:
            raise RpcError("Worker disabled or independent NetSwap deployment evidence missing")
        expires = self.clock() + self.settings.quote_validity
        self._chain()
        block, block_hash = self._head()
        for target, expected in self.deployment.contracts():
            if runtime_hash(self.rpc("eth_getCode", target, block)) != expected:
                raise RpcError("NetSwap deployed code mismatch")
        pair = self.deployment.pair
        if (self._call(ROUTER, block, "factory") != FACTORY
                or self._call(ROUTER, block, "Metis") != METIS
                or self._call(FACTORY, block, "getPair", METIS, M_USDT) != pair
                or self._call(pair, block, "factory") != FACTORY):
            raise RpcError("unexpected Router, native endpoint, Factory or pair")
        token0 = self._call(pair, block, "token0")
        token1 = self._call(pair, block, "token1")
        if {token0, token1} != {METIS, M_USDT}:
            raise RpcError("unexpected pair tokens")
        if (self._call(METIS, block, "decimals"), self._call(M_USDT, block, "decimals")) != (18, 6):
            raise RpcError("unexpected token decimals")
        reserve0, reserve1, _ = self._call(pair, block, "getReserves")
        native, stable = (reserve0, reserve1) if token0 == METIS else (reserve1, reserve0)
        fee = self._call(FACTORY, block, "feeRate")
        amount = native_units(self.settings.amount)
        if not (0 < amount < native and native + amount < 2**112 and stable > 0 and 0 <= fee < 1000):
            raise RpcError("invalid reserves, volume or Factory fee")
        multiplier = 1000 - fee
        buy = stable * amount * 1000 // ((native - amount) * multiplier) + 1
        sell = amount * multiplier * stable // (native * 1000 + amount * multiplier)
        if (not sell or buy + stable >= 2**112
                or self._call(ROUTER, block, "getAmountsIn", amount, [M_USDT, METIS]) != (buy, amount)
                or self._call(ROUTER, block, "getAmountsOut", amount, [METIS, M_USDT]) != (amount, sell)):
            raise RpcError("Router quotes do not match exact-volume reserve math")
        result = Quote(amount, buy, sell, native, stable, fee, block, block_hash, self.clock(), expires)
        self.require_current(result)
        if self.logger:
            self.logger.info("METIS volume %s; buy %s, sell %s m.USDT/METIS",
                             self.settings.amount, result.buy_price, result.sell_price)
            self.logger.debug("block=%s buy=%d sell=%d reserves=%d/%d fee=%d/1000",
                              block, buy, sell, native, stable, fee)
        return result

    def require_current(self, quote, intent=None):
        if (self._hash(quote.block) != quote.block_hash or self.clock() >= quote.expires
                or (intent is not None and self.wall_clock() >= intent.deadline)):
            raise RpcError("NetSwap quote expired or reorganized")

    def diagnostic_gas(self, intent, quote, account):
        """Read-only L2 gas diagnostic. This does not establish a total fee bound."""
        self.require_current(quote, intent)
        units = quantity(self.rpc("eth_estimateGas", {
            "from": address(account), "to": intent.target,
            "data": "0x" + intent.data.hex(), "value": hex(intent.value),
        }, quote.block))
        gas_price = quantity(self.rpc("eth_gasPrice"))
        self.require_current(quote, intent)
        if units < 21000 or gas_price == 0:
            raise RpcError("invalid L2 gas estimate")
        return units, gas_price

    def prepare(self, side, quote, account):
        self.require_current(quote)
        if not self.settings.enabled or quote.amount != native_units(self.settings.amount):
            raise RpcError("quote no longer matches Worker settings")
        expiry = int(self.wall_clock()) + self.settings.deadline
        account = address(account)
        bps = self.settings.slippage_bps
        if side == "BUY":
            limit = quote.buy * (10000 + bps) // 10000
            data = calldata("swapTokensForExactMetis", quote.amount, limit, [M_USDT, METIS], account, expiry)
            return Intent("BUY", ROUTER, data, 0, limit, expiry)
        if side == "SELL":
            limit = ceil_div(quote.sell * (10000 - bps), 10000)
            data = calldata("swapExactMetisForTokens", limit, [METIS, M_USDT], account, expiry)
            return Intent("SELL", ROUTER, data, quote.amount, limit, expiry)
        raise ValueError("invalid swap direction")
