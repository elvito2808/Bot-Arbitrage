"""Fixed-route source-derived quoting, with independently pinned deployed code."""

from dataclasses import dataclass, replace
from decimal import Decimal
import json
from pathlib import Path
import re
from time import monotonic, time

import rlp
from Crypto.Hash import keccak
from eth_abi import decode, encode
from eth_abi.exceptions import DecodingError, EncodingError

from dex.saucerswap.client import ceil_div
from dex.saucerswap.config import address
from dex.saucerswap.evidence import runtime_hash
from dex.saucerswap.rpc import ReadOnlyRpc, RpcError, quantity, rpc_reads

from .config import (
    CHAIN_ID, FACTORY, GAS_PRICE_ORACLE, METIS, M_USDC, M_USDT, NATIVE_SCALE,
    PAIR, ROUTER, SHANGHAI_BLOCK, STABLE_SCALE, USDC_PAIR, Settings, native_units,
)

ABI = json.loads((Path(__file__).parent / "abi" / "exchange.json").read_text())


POOL_FEE_BPS = 30
PAPER_SLIPPAGE_BPS = 50


def get_v2_amount_out_int(amount_in, reserve_in, reserve_out, fee_bps):
    amount_in_with_fee = amount_in * (10000 - fee_bps) // 10000
    denominator = reserve_in + amount_in_with_fee
    if denominator == 0:
        return 0
    return amount_in_with_fee * reserve_out // denominator


def get_v2_amount_in_int(amount_out, reserve_in, reserve_out, fee_bps):
    numerator = reserve_in * amount_out
    denominator = (reserve_out - amount_out) * (10000 - fee_bps) // 10000
    if denominator <= 0:
        return float("inf")
    return numerator // denominator + 1


def calldata(method, *args):
    inputs, _ = ABI[method]
    signature = f"{method}({','.join(inputs)})".encode()
    return keccak.new(digest_bits=256, data=signature).digest()[:4] + encode(inputs, args)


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

    def _calls(self, block, calls):
        return tuple(self._decode(call[1], raw) for call, raw in zip(calls, rpc_reads(self.rpc, [
            ("eth_call", {"to": target, "data": "0x" + calldata(method, *args).hex()}, block)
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
        native, stable, allowance = rpc_reads(self.rpc, (
            ("eth_getBalance", account, block),
            ("eth_call", {"to": M_USDT, "data": "0x" + calldata("balanceOf", account).hex()}, block),
            ("eth_call", {"to": M_USDT, "data": "0x" + calldata("allowance", account, ROUTER).hex()}, block),
        ))
        balances = Balances(quantity(native), self._decode("balanceOf", stable), self._decode("allowance", allowance))
        if self._hash(block) != block_hash:
            raise RpcError("balance block reorganized")
        return balances

    def quote(self):
        if not self.settings.enabled or self.deployment is None:
            raise RpcError("Worker disabled or independent NetSwap deployment evidence missing")
        return self._route_quote(self.deployment.pair, self.deployment.contracts())

    def observe_market(self):
        """Read the deterministic route for Simulation without certifying deployed bytecode."""
        if self.deployment is not None:
            return self.quote()
        if not self.settings.enabled:
            raise RpcError("Worker disabled")
        return self._route_quote(PAIR, tuple((target, None) for target in (ROUTER, FACTORY, PAIR, METIS, M_USDT)))

    def pool_quote(self):
        """Price the configured Simulation pool from its current reserves."""
        started = self.clock()
        reserves = self._call(PAIR, "latest", "getReserves")
        return self._pool_quote(reserves, M_USDT, "m.USDT", self.settings, started)

    def usdc_pool_quote(self, settings):
        started = self.clock()
        self._chain()
        with_reserves = (
            (USDC_PAIR, "getReserves"), (USDC_PAIR, "factory"),
            (USDC_PAIR, "token0"), (USDC_PAIR, "token1"),
            (METIS, "decimals"), (M_USDC, "decimals"), (FACTORY, "feeRate"),
        )
        reserves, factory, token0, token1, native_decimals, stable_decimals, fee = self._calls(
            "latest", with_reserves
        )
        if (factory, token0, token1, native_decimals, stable_decimals, fee) != (
            FACTORY, METIS, M_USDC, 18, 6, POOL_FEE_BPS // 10
        ):
            raise RpcError("unexpected NetSwap m.USDC pool metadata")
        return self._pool_quote(reserves, M_USDC, "m.USDC", settings, started)

    def _pool_quote(self, reserves, stable_token, stable_symbol, settings, started):
        reserve0, reserve1, _ = reserves
        native, stable = (reserve0, reserve1) if int(METIS, 16) < int(stable_token, 16) else (reserve1, reserve0)
        amount = native_units(settings.amount)
        buy = get_v2_amount_in_int(amount, stable, native, POOL_FEE_BPS)
        sell = get_v2_amount_out_int(amount, native, stable, POOL_FEE_BPS)
        if not isinstance(buy, int) or stable <= 0 or sell <= 0:
            raise RpcError("NetSwap pool cannot quote the configured volume")
        received = self.clock()
        quote = Quote(amount, buy, sell, native, stable, POOL_FEE_BPS // 10, "latest", "",
                      received, started + settings.quote_validity)
        if self.logger:
            self.logger.info("METIS volume %s; buy %s, sell %s %s/METIS",
                             settings.amount, quote.buy_price, quote.sell_price, stable_symbol)
            self.logger.debug("METIS/%s buy=%d sell=%d reserves=%d/%d fee_bps=%d received=%s expires=%s",
                              stable_symbol, buy, sell, native, stable, POOL_FEE_BPS, received, quote.expires)
        return quote

    def usdc_balance(self, account):
        return self._call(M_USDC, "latest", "balanceOf", address(account))

    def anchor_fee_quote(self, quote):
        block, block_hash = self._head()
        return replace(quote, block=block, block_hash=block_hash)

    def _route_quote(self, pair, contracts):
        self._chain()
        expires = self.clock() + self.settings.quote_validity
        block, block_hash = self._head()
        codes = rpc_reads(self.rpc, (("eth_getCode", target, block) for target, _ in contracts))
        for (_, expected), code in zip(contracts, codes, strict=True):
            observed = runtime_hash(code)
            if expected is not None and observed != expected:
                raise RpcError("NetSwap deployed code mismatch")
        factory, native_token, pair_address, pair_factory, token0, token1, scale0, scale1, reserves, fee = self._calls(
            block, ((ROUTER, "factory"), (ROUTER, "Metis"), (FACTORY, "getPair", METIS, M_USDT),
                    (pair, "factory"), (pair, "token0"), (pair, "token1"), (METIS, "decimals"),
                    (M_USDT, "decimals"), (pair, "getReserves"), (FACTORY, "feeRate"))
        )
        if (factory, native_token, pair_address, pair_factory) != (FACTORY, METIS, pair, FACTORY):
            raise RpcError("unexpected Router, native endpoint, Factory or pair")
        if {token0, token1} != {METIS, M_USDT}:
            raise RpcError("unexpected pair tokens")
        if (scale0, scale1) != (18, 6):
            raise RpcError("unexpected token decimals")
        reserve0, reserve1, _ = reserves
        native, stable = (reserve0, reserve1) if token0 == METIS else (reserve1, reserve0)
        amount = native_units(self.settings.amount)
        if not (0 < amount < native and native + amount < 2**112 and stable > 0 and 0 <= fee < 1000):
            raise RpcError("invalid reserves, volume or Factory fee")
        multiplier = 1000 - fee
        buy = stable * amount * 1000 // ((native - amount) * multiplier) + 1
        sell = amount * multiplier * stable // (native * 1000 + amount * multiplier)
        if not sell or buy + stable >= 2**112:
            raise RpcError("invalid NetSwap reserve quote")
        router_buy, router_sell = self._calls(block, (
            (ROUTER, "getAmountsIn", amount, [M_USDT, METIS]),
            (ROUTER, "getAmountsOut", amount, [METIS, M_USDT]),
        ))
        if router_buy != (buy, amount) or router_sell != (amount, sell):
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
                                    gas * price + (l1 or 0), l1)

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
        if not self.settings.enabled or quote.amount != native_units(self.settings.amount):
            raise RpcError("quote no longer matches Worker settings")
        expiry = int(self.wall_clock()) + self.settings.deadline
        account = address(account)
        bps = self.settings.slippage_bps if slippage_bps is None else slippage_bps
        if side == "BUY":
            limit = quote.buy * (10000 + bps) // 10000
            data = calldata("swapTokensForExactMetis", quote.amount, limit, [M_USDT, METIS], account, expiry)
            return Intent("BUY", ROUTER, data, 0, limit, expiry)
        if side == "SELL":
            limit = ceil_div(quote.sell * (10000 - bps), 10000)
            data = calldata("swapExactMetisForTokens", limit, [METIS, M_USDT], account, expiry)
            return Intent("SELL", ROUTER, data, quote.amount, limit, expiry)
        raise ValueError("invalid swap direction")
