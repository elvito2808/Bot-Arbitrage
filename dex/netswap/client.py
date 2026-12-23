"""Fixed-route source-derived quoting, with optional runtime pins."""

from dataclasses import dataclass
import telemetry_writer as telemetry
import time as telemetry_time
from decimal import Decimal
import json
from pathlib import Path
import re
from time import monotonic, time

import rlp
from eth_utils import get_abi_input_types, get_abi_output_types
from web3 import Web3
from functools import lru_cache
from eth_abi.exceptions import DecodingError, EncodingError

from config import address
from rpc import TransportError, ReadOnlyRpc, RpcError, quantity, rpc_reads

from .config import (
    CHAIN_ID, FACTORY, GAS_PRICE_ORACLE, METIS, M_USDT, M_USDC, USDC_PAIR, NATIVE_SCALE,
    PAIR, ROUTER, SHANGHAI_BLOCK, STABLE_SCALE, Settings, native_units,
)


def ceil_div(numerator, denominator):
    return -(-numerator // denominator)


def runtime_hash(code):
    if not isinstance(code, str) or not re.fullmatch(r"0x(?:[0-9a-fA-F]{2})+", code):
        raise RpcError("missing or malformed deployed runtime bytecode")
    return "0x" + Web3.keccak(hexstr=code).hex()


WEB3 = Web3()
ABIS = {name: json.loads((Path(__file__).parent / "abi" / f"{name}.json").read_text())
        for name in ("pair", "erc20", "factory", "oracle", "router")}
FUNCTIONS = {item["name"]: (name, item) for name, entries in ABIS.items()
             for item in entries if item["type"] == "function"}
ABI = {method: (get_abi_input_types(item), get_abi_output_types(item))
       for method, (_, item) in FUNCTIONS.items()}
PAPER_SLIPPAGE_BPS = 50


@lru_cache(maxsize=None)
def contract(name, target=None):
    return WEB3.eth.contract(address=Web3.to_checksum_address(target) if target else None, abi=ABIS[name])


def calldata(method, *args, target=None):
    name, _ = FUNCTIONS[method]
    if method == "factory" and target and target != ROUTER:
        name = "pair"
    values = [Web3.to_checksum_address(v) if t == "address" else
              list(map(Web3.to_checksum_address, v)) if t == "address[]" else v
              for t, v in zip(ABI[method][0], args, strict=True)]
    return Web3.to_bytes(hexstr=contract(name, target).encode_abi(method, args=values))


class NetSwapQuoteUnavailable(RpcError):
    """A local freshness or canonical-block check rejected the quote."""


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
    stable_token: str = M_USDT

    def owner_cost(self, side):
        # Factory fee is already in Router amounts. Never rebate an expensive pool.
        gross = Decimal(self.buy if side == "buy" else self.sell) / STABLE_SCALE
        return gross * max(0, 3 - self.fee_rate) / 1000

    def stable_fee(self, wei):
        return ceil_div(wei * self.stable_reserve, self.native_reserve)

    @property
    def buy_price(self):
        return (Decimal(self.buy) / STABLE_SCALE) / (Decimal(self.amount) / NATIVE_SCALE)

    @property
    def sell_price(self):
        return (Decimal(self.sell) / STABLE_SCALE) / (Decimal(self.amount) / NATIVE_SCALE)


@dataclass(frozen=True)
class FinalizedTransaction:
    transaction_hash: str
    block_hash: str
    sender: str
    target: str
    nonce: int
    succeeded: bool
    network_fee: int
    separate_l1_fee: int | None
    logs: tuple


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
                 clock=monotonic, wall_clock=time, logger=None, stable_token=M_USDT):
        if stable_token not in (M_USDT, M_USDC):
            raise ValueError("unsupported route")
        self.stable_token = stable_token
        self.rpc, self.deployment, self.settings = rpc, deployment, settings
        self.clock, self.wall_clock, self.logger = clock, wall_clock, logger

        self.invalid = False
        self.validated = False
        self.liquid = None
        self.cached = None
        self.disconnected = False
        self.pair = USDC_PAIR if stable_token == M_USDC else deployment.pair if deployment else PAIR

    def connect(self):
        self._chain()
        if self.logger:
            self.logger.info("Metis Andromeda RPC connected; chain %s", CHAIN_ID)

    def _chain(self):
        if quantity(self.rpc("eth_chainId")) != CHAIN_ID:
            raise RpcError("unexpected Metis chain")

    def _calls(self, block, calls):
        return tuple(self._decode(call[1], raw) for call, raw in zip(calls, rpc_reads(self.rpc, [
            ("eth_call", {"to": target, "data": "0x" + calldata(method, *args, target=target).hex()}, block)
            for target, method, *args in calls
        ]), strict=True))

    def _call(self, target, block, method, *args):
        result, = self._calls(block, ((target, method, *args),))
        return result

    @staticmethod
    def _decode(method, raw):
        try:
            if not isinstance(raw, str) or not re.fullmatch(r"0x(?:[0-9a-fA-F]{2})+", raw):
                raise ValueError
            result = bytes.fromhex(raw[2:])
            outputs = ABI[method][1]
            values = WEB3.codec.decode(outputs, result)
            if WEB3.codec.encode(outputs, values) != result:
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

    def balances(self, account, block=None, *, token=None):
        token = token or self.stable_token
        account = address(account)
        block, block_hash = self._head() if block is None else (block, self._hash(block))
        native, stable, allowance = rpc_reads(self.rpc, (
            ("eth_getBalance", account, block),
            ("eth_call", {"to": token, "data": "0x" + calldata("balanceOf", account, target=token).hex()}, block),
            ("eth_call", {"to": token, "data": "0x" + calldata("allowance", account, ROUTER, target=token).hex()}, block),
        ))
        balances = Balances(quantity(native), self._decode("balanceOf", stable), self._decode("allowance", allowance))
        if self._hash(block) != block_hash:
            raise RpcError("balance block reorganized")
        return balances

    def validate(self, *, connected=False):
        self.validated = False
        self.cached = self.liquid = None
        self.disconnected = False
        if not connected:
            self.connect()
        pair = self.pair
        pins = dict(self.deployment.contracts()) if self.deployment else {}
        if self.deployment and self.stable_token == M_USDC:
            pins.update({pair: self.deployment.usdc_pair_hash, M_USDC: self.deployment.usdc_token_hash})
        targets = {ROUTER: "router", FACTORY: "factory", pair: "pair",
                   METIS: "erc20", self.stable_token: "erc20"}
        block, anchor = self._head()
        codes = rpc_reads(self.rpc, (("eth_getCode", target, block) for target in targets))
        for target, code in zip(targets, codes, strict=True):
            observed = runtime_hash(code)
            if pins.get(target) and observed != pins[target]:
                raise RpcError("NetSwap deployed code mismatch")
            contract(targets[target], target)
        factory, native, pool, source, first, second, base_scale, scale = self._calls(block, (
            (ROUTER, "factory"), (ROUTER, "Metis"), (FACTORY, "getPair", METIS, self.stable_token),
            (pair, "factory"), (pair, "token0"), (pair, "token1"), (METIS, "decimals"),
            (self.stable_token, "decimals")))
        if (factory, native, pool, source) != (FACTORY, METIS, pair, FACTORY):
            raise RpcError("unexpected Router, native endpoint, Factory or pair")
        if [first, second] != sorted((METIS, self.stable_token)):
            raise RpcError("unexpected pair tokens")
        if (base_scale, scale) != (18, 6):
            raise RpcError("unexpected token decimals")
        if self._hash(block) != anchor:
            raise RpcError("validation block reorganized")
        self.validated = True
        self.disconnected = False

    def liquidity(self, reserves=None):
        if not self.validated:
            return False
        a, b, _ = reserves or self._call(self.pair, "latest", "getReserves")
        self.liquid = bool(a and b)
        if not self.liquid:
            self.cached = None
        return self.liquid

    def quote(self, frame=None):
        if self.invalid or not self.settings.enabled or self.liquid is False:
            telemetry.note("RPC",False,reason="quote_failed",source="quote_cycle")
            raise RpcError("Worker disabled or zero liquidity")
        if not self.validated:
            self.validate()
        started=telemetry_time.monotonic()
        try:
            result = self._route_quote(frame)
        except RpcError as error:
            telemetry.note("RPC",False,(telemetry_time.monotonic()-started)*1000,source="quote_cycle",reason="rate_limited" if str(error).endswith("HTTP 429") else "quote_failed")
            self.disconnected = isinstance(error, TransportError)
            if self.cached and self.clock() < self.cached.expires and self.cached.amount == native_units(self.settings.amount):
                return self.cached
            raise
        self.disconnected = False
        self.cached = result
        duration=(telemetry_time.monotonic()-started)*1000
        telemetry.net_rpc_success(result,duration)
        telemetry.net_quote(result,duration)
        return result

    observe_market = quote

    def _route_quote(self, frame):
        # Only the canonical block and its Factory fee are shared within one cycle.
        if frame and FACTORY in frame:
            block, block_hash, fee = frame[FACTORY]
            reserves = self._call(self.pair, block, "getReserves")
        else:
            block, block_hash = self._head()
            reserves, fee = self._calls(block, ((self.pair, "getReserves"), (FACTORY, "feeRate")))
            if frame is not None and 0 <= fee < 1000:
                frame[FACTORY] = block, block_hash, fee
        if not self.liquidity(reserves):
            raise RpcError("zero liquidity")
        received = self.clock()
        expires = received + self.settings.quote_validity
        reserve0, reserve1, _ = reserves
        native, stable = (reserve0, reserve1) if METIS < self.stable_token else (reserve1, reserve0)
        amount = native_units(self.settings.amount)
        if not (0 < amount < native and native + amount < 2**112 and stable > 0 and 0 <= fee < 1000):
            raise RpcError("invalid reserves, volume or Factory fee")
        multiplier = 1000 - fee
        buy = stable * amount * 1000 // ((native - amount) * multiplier) + 1
        sell = amount * multiplier * stable // (native * 1000 + amount * multiplier)
        if not sell or buy + stable >= 2**112:
            raise RpcError("invalid NetSwap reserve quote")
        result = Quote(amount, buy, sell, native, stable, fee, block, block_hash, received, expires, self.stable_token)
        if self.logger:
            self.logger.debug("METIS volume %s; buy %s, sell %s stable/METIS token=%s",
                             self.settings.amount, result.buy_price, result.sell_price, self.stable_token)
            self.logger.debug("block=%s buy=%d sell=%d reserves=%d/%d fee=%d/1000",
                              block, buy, sell, native, stable, fee)
        return result

    def require_current(self, quote, intent=None):
        self._require_fresh(quote, intent)
        if self._hash(quote.block) != quote.block_hash:
            raise NetSwapQuoteUnavailable("NetSwap quoted block hash changed")
        self._require_fresh(quote, intent)

    def _require_fresh(self, quote, intent=None):
        if self.clock() >= quote.expires:
            raise NetSwapQuoteUnavailable("NetSwap quote freshness expired")
        if intent is not None and self.wall_clock() >= intent.deadline:
            raise NetSwapQuoteUnavailable("NetSwap intent deadline expired")

    def finalized_transaction(self, tx_hash):
        """Read a finalized, canonical receipt without inferring asset movements."""
        if not isinstance(tx_hash, str) or not re.fullmatch(r"0x[0-9a-f]{64}", tx_hash):
            raise ValueError("invalid Metis transaction hash")
        if not self.validated:
            self._chain()
        receipt = self.rpc("eth_getTransactionReceipt", tx_hash)
        if receipt is None:
            return None
        tx = self.rpc("eth_getTransactionByHash", tx_hash)
        final = self.rpc("eth_getBlockByNumber", "finalized", False)
        if not all(isinstance(item, dict) for item in (receipt, tx, final)):
            raise RpcError("Metis receipt, transaction or finality evidence unavailable")
        block = receipt.get("blockNumber")
        height = quantity(block)
        final_block = final.get("number")
        if height > quantity(final_block):
            return None
        block_hash = self._hash(block)
        if (self._hash(final_block) != final.get("hash")
                or receipt.get("transactionHash") != tx_hash or tx.get("hash") != tx_hash
                or receipt.get("blockHash") != block_hash or tx.get("blockHash") != block_hash
                or tx.get("blockNumber") != block
                or quantity(receipt.get("transactionIndex")) != quantity(tx.get("transactionIndex"))):
            raise RpcError("Metis receipt identity or finalized block mismatch")
        try:
            sender, target = address(tx.get("from")), address(tx.get("to"))
            if sender != address(receipt.get("from")) or target != address(receipt.get("to")):
                raise ValueError
        except ValueError:
            raise RpcError("Metis receipt address mismatch") from None
        status = quantity(receipt.get("status"))
        nonce = quantity(tx.get("nonce"))
        gas = quantity(receipt.get("gasUsed"))
        price = quantity(receipt.get("effectiveGasPrice"))
        if (status not in (0, 1) or nonce >= 2**64 or quantity(tx.get("v")) not in {2 * CHAIN_ID + 35, 2 * CHAIN_ID + 36}
                or not 0 < gas <= quantity(tx.get("gas"))
                or price != quantity(tx.get("gasPrice")) or not price):
            raise RpcError("invalid Metis legacy receipt fee or status")
        l1 = quantity(receipt.get("l1Fee")) if height >= SHANGHAI_BLOCK else None
        return FinalizedTransaction(tx_hash, block_hash, sender, target, nonce, status == 1,
                                    gas * price + (l1 or 0), l1, tuple(receipt.get("logs", ())))

    def observe_nonce(self, account, quote):
        account = address(account)
        confirmed = quantity(self.rpc("eth_getTransactionCount", account, quote.block))
        pending = quantity(self.rpc("eth_getTransactionCount", account, "pending"))
        self.require_current(quote)
        if not 0 <= confirmed <= pending < 2**64 - 1:
            raise RpcError("inconsistent Metis account nonce")
        return confirmed, pending

    def estimate_network_fee(self, intent, quote, account, nonce):
        """Return observed fee estimates. Older blocks include L1 in the gas estimate."""
        if type(nonce) is not int or not 0 <= nonce < 2**64 - 1:
            raise RpcError("invalid Metis fee-estimation nonce")
        units, price = self.diagnostic_gas(intent, quote, account)
        return self.price_gas(intent, quote, nonce, units, price)

    def price_gas(self, intent, quote, nonce, units, price):
        if units < 21000 or price <= 0:
            raise RpcError("invalid gas evidence")
        if quantity(quote.block) < SHANGHAI_BLOCK:
            return units * price, None
        payload = rlp.encode([nonce, price, units, bytes.fromhex(address(intent.target)[2:]),
                              intent.value, intent.data])
        l1 = self._call(GAS_PRICE_ORACLE, quote.block, "getL1Fee", payload)
        self.require_current(quote, intent)
        return units * price + l1, l1

    def diagnostic_gas(self, intent, quote, account):
        """Read-only gas diagnostic. Fee coverage depends on the Andromeda fork."""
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
        return self._prepare_intent(side, quote, account)

    def prepare_observation(self, side, quote, account):
        """Build Simulation terms with fixed 0.5% slippage."""
        self._require_fresh(quote)
        return self._prepare_intent(side, quote, account, slippage_bps=PAPER_SLIPPAGE_BPS)

    def _prepare_intent(self, side, quote, account, *, slippage_bps=None):
        if quote.stable_token != self.stable_token or not self.settings.enabled or quote.amount != native_units(self.settings.amount):
            raise RpcError("quote no longer matches Worker settings")
        expiry = int(self.wall_clock()) + self.settings.deadline
        account = address(account)
        bps = self.settings.slippage_bps if slippage_bps is None else slippage_bps
        if side == "BUY":
            limit = quote.buy * (10000 + bps) // 10000
            data = calldata("swapTokensForExactMetis", quote.amount, limit, [self.stable_token, METIS], account, expiry, target=ROUTER)
            return Intent("BUY", ROUTER, data, 0, limit, expiry)
        if side == "SELL":
            limit = ceil_div(quote.sell * (10000 - bps), 10000)
            data = calldata("swapExactMetisForTokens", limit, [METIS, self.stable_token], account, expiry, target=ROUTER)
            return Intent("SELL", ROUTER, data, quote.amount, limit, expiry)
        raise ValueError("invalid swap direction")
