"""Fixed-route SaucerSwap V1 observations and unsigned swap diagnostics."""

from dataclasses import dataclass
from decimal import Decimal
import re
from time import monotonic, time

from .config import (
    CHAIN_ID, HBAR_SCALE, HTS_SUCCESS, HTS_SYSTEM_CONTRACT, USDC_SCALE, WEIBARS_PER_TINYBAR, Deployment, Settings,
    address, atomic, long_zero,
)
from network_read import read_budget

from .rpc import ABI, RpcError, calldata, decode_contract_result, quantity, rpc_reads


@dataclass(frozen=True)
class HtsObservation:
    usdc_associated: bool | None
    usdc_fees: tuple | None
    whbar_fees: tuple | None


@dataclass(frozen=True)
class Liquidity:
    hbar_units: int
    usdc_units: int

    @property
    def hbar(self):
        return Decimal(self.hbar_units) / HBAR_SCALE

    @property
    def usdc(self):
        return Decimal(self.usdc_units) / USDC_SCALE

    def usdc_fee(self, tinybars):
        # The reserve ratio converts the native fee and rounds the cost upward.
        return Decimal(ceil_div(tinybars * self.usdc_units, self.hbar_units)) / USDC_SCALE


@dataclass(frozen=True)
class Balances:
    hbar_units: int
    usdc_units: int
    usdc_allowance: int


@dataclass(frozen=True)
class Quote:
    hbar_units: int
    buy_usdc_units: int
    sell_usdc_units: int
    received: float
    expires: float
    liquidity: Liquidity
    block: str
    block_hash: str = ""

    @property
    def amount(self):
        return Decimal(self.hbar_units) / HBAR_SCALE

    @property
    def buy_total(self):
        return Decimal(self.buy_usdc_units) / USDC_SCALE

    @property
    def sell_total(self):
        return Decimal(self.sell_usdc_units) / USDC_SCALE

    @property
    def buy_price(self):
        return self.buy_total / self.amount

    @property
    def sell_price(self):
        return self.sell_total / self.amount


@dataclass(frozen=True)
class Swap:
    side: str
    transaction: dict
    usdc_limit: int
    deadline: int


def ceil_div(numerator, denominator):
    return -(-numerator // denominator)


class SaucerSwap:
    def __init__(self, rpc, settings=Settings(), deployment=Deployment(), *,
                 clock=monotonic, wall_clock=time, logger=None):
        self.rpc = rpc
        self.settings = settings
        self.deployment = deployment
        self.router = long_zero(deployment.router)
        self.factory = long_zero(deployment.factory)
        self.whbar = long_zero(deployment.whbar)
        self.usdc = long_zero(deployment.usdc)
        self.pool = address(deployment.pool_evm)
        self.clock = clock
        self.wall_clock = wall_clock
        self.logger = logger

    def connect(self):
        if quantity(self.rpc("eth_chainId")) != CHAIN_ID:
            raise RpcError("unexpected Hedera chain")
        if self.logger:
            self.logger.info("Hedera Mainnet RPC connected, chain %d, router %s, pool %s, ABI entries %d",
                             CHAIN_ID, self.router, self.pool, len(ABI))

    def _calls(self, block, calls):
        raw = rpc_reads(self.rpc, [
            ("eth_call", {"to": target, "data": calldata(method, *args)}, block)
            for target, method, *args in calls
        ])
        return tuple(decode_contract_result(call[1], value) for call, value in zip(calls, raw, strict=True))

    def liquidity(self, block):
        factory, pair = self._calls(block, (
            (self.router, "factory"), (self.factory, "getPair", self.whbar, self.usdc),
        ))
        if factory != self.factory:
            raise RpcError("router factory identity mismatch")
        if pair != self.pool:
            raise RpcError("fixed pool identity mismatch")
        pair_factory, token0, token1, scale0, scale1, reserves = self._calls(block, (
            (self.pool, "factory"), (self.pool, "token0"), (self.pool, "token1"),
            (self.whbar, "decimals"), (self.usdc, "decimals"), (self.pool, "getReserves"),
        ))
        if pair_factory != self.factory:
            raise RpcError("pair factory identity mismatch")
        if {token0, token1} != {self.whbar, self.usdc}:
            raise RpcError("unexpected pool token ordering or identity")
        if (scale0, scale1) != (8, 6):
            raise RpcError("unexpected token decimals")
        reserve0, reserve1, _ = reserves
        if min(reserve0, reserve1) <= 0:
            raise RpcError("fixed pool has no liquidity")
        reserves = (reserve0, reserve1) if token0 == self.whbar else (reserve1, reserve0)
        return Liquidity(*reserves)

    def balances(self, account, block="latest"):
        account = address(account)
        amount, stable, allowance = rpc_reads(self.rpc, (
            ("eth_getBalance", account, block),
            ("eth_call", {"to": self.usdc, "data": calldata("balanceOf", account)}, block),
            ("eth_call", {"to": self.usdc, "data": calldata("allowance", account, self.router)}, block),
        ))
        amount = quantity(amount)
        native, remainder = divmod(amount, WEIBARS_PER_TINYBAR)
        if remainder:
            raise RpcError("native balance has fractional tinybars")
        return Balances(
            native,
            decode_contract_result("balanceOf", stable),
            decode_contract_result("allowance", allowance),
        )

    def usdc_association(self, wallet, block="latest"):
        raw = self.rpc("eth_call", {
            "from": address(wallet), "to": self.usdc, "data": calldata("isAssociated"),
        }, block)
        return decode_contract_result("isAssociated", raw)

    def token_custom_fees(self, token, wallet, block="latest"):
        raw = self.rpc("eth_call", {
            "from": address(wallet), "to": HTS_SYSTEM_CONTRACT,
            "data": calldata("getTokenCustomFees", address(token)),
        }, block)
        status, fixed, fractional, royalty = decode_contract_result("getTokenCustomFees", raw)
        if status != HTS_SUCCESS:
            raise RpcError(f"getTokenCustomFees returned HTS status {status}")
        return fixed, fractional, royalty

    def observe_hts(self, wallet, block="latest"):
        def observe(label, operation):
            try:
                with read_budget(1):
                    return operation()
            except (RpcError, OSError) as error:
                if self.logger:
                    detail = str(error) if isinstance(error, RpcError) else "network read failed"
                    self.logger.warning("Hedera %s unknown (%s)", label, detail)
                return None

        associated = observe("USDC association", lambda: self.usdc_association(wallet, block))
        if associated is not None and self.logger:
            self.logger.info("Hedera USDC association=%s", "associated" if associated else "not associated")
        schedules = []
        for label, token in (("USDC", self.usdc), ("WHBAR", self.whbar)):
            schedule = observe(f"{label} HTS custom fee schedule", lambda: self.token_custom_fees(token, wallet, block))
            schedules.append(schedule)
            if schedule is not None and self.logger:
                self.logger.info("Hedera %s HTS custom fees fixed=%d fractional=%d royalty=%d",
                                 label, *(len(group) for group in schedule))
                self.logger.debug("Hedera %s HTS custom fee schedule=%s", label, schedule)
        return HtsObservation(associated, *schedules)

    def quote(self):
        if not self.settings.enabled:
            raise RpcError("Worker is disabled")
        if quantity(self.rpc("eth_chainId")) != CHAIN_ID:
            raise RpcError("unexpected Hedera chain")
        started = self.clock()
        block = self.rpc("eth_blockNumber")
        quantity(block)
        before = self._block_hash(block)
        liquidity = self.liquidity(block)
        amount = atomic(self.settings.amount, HBAR_SCALE)
        if amount >= liquidity.hbar_units:
            raise RpcError("fixed pool cannot fill configured HBAR buy volume")
        buy, sell = self._calls(block, (
            (self.router, "getAmountsIn", amount, [self.usdc, self.whbar]),
            (self.router, "getAmountsOut", amount, [self.whbar, self.usdc]),
        ))
        if (len(buy) != 2 or len(sell) != 2 or buy[1] != amount or sell[0] != amount
                or buy[0] <= 0 or not 0 < sell[1] < liquidity.usdc_units):
            raise RpcError("Router response does not match the fixed-volume quote")
        if before != self._block_hash(block):
            raise RpcError("quote block changed during snapshot")
        received = self.clock()
        expires = started + self.settings.quote_validity
        if received >= expires:
            raise RpcError("quote expired during collection")
        quote = Quote(amount, buy[0], sell[1], received, expires, liquidity, block, before)
        if self.logger:
            self.logger.info("HBAR volume %s, buy %s, sell %s USDC/HBAR, reserves %s HBAR / %s USDC",
                             quote.amount, quote.buy_price, quote.sell_price, liquidity.hbar, liquidity.usdc)
            self.logger.debug("block=%s raw_buy=%s raw_sell=%s raw_reserves=%s",
                              block, buy, sell, liquidity)
        return quote

    def _block_hash(self, block):
        result = self.rpc("eth_getBlockByNumber", block, False)
        if not isinstance(result, dict) or result.get("number") != block:
            raise RpcError("invalid quote block")
        block_hash = result.get("hash")
        if not isinstance(block_hash, str) or not re.fullmatch(r"0x[0-9a-f]{64}", block_hash):
            raise RpcError("missing quote block hash")
        return block_hash

    def require_current(self, quote, swap=None):
        if self.clock() >= quote.expires or (swap and self.wall_clock() >= swap.deadline):
            raise RpcError("quote or swap expired")

    def require_canonical(self, quote):
        if not quote.block_hash or self._block_hash(quote.block) != quote.block_hash:
            raise RpcError("quote block is no longer canonical")
        self.require_current(quote)

    def prepare(self, side, quote, account):
        if (not self.settings.enabled or self.clock() >= quote.expires
                or quote.hbar_units != atomic(self.settings.amount, HBAR_SCALE)):
            raise RpcError("quote expired, disabled, or inconsistent with Worker settings")
        account = address(account)
        expiry = int(self.wall_clock()) + self.settings.deadline
        bps = self.settings.slippage_bps
        if side == "BUY":
            # Round toward the quoted amount so quantization never widens the limit.
            limit = quote.buy_usdc_units * (10000 + bps) // 10000
            data = calldata("swapTokensForExactETH", quote.hbar_units, limit,
                            [self.usdc, self.whbar], account, expiry)
            value = 0
        elif side == "SELL":
            limit = ceil_div(quote.sell_usdc_units * (10000 - bps), 10000)
            data = calldata("swapExactETHForTokens", limit, [self.whbar, self.usdc], account, expiry)
            value = quote.hbar_units * WEIBARS_PER_TINYBAR
        else:
            raise ValueError("invalid swap direction")
        if self.logger:
            self.logger.debug("side=%s slippage_bps=%d USDC_limit=%d deadline=%d",
                              side, bps, limit, expiry)
        return Swap(side, {"from": account, "to": self.router, "data": data, "value": hex(value)},
                    limit, expiry)

    def estimate_relay_fee(self, swap, quote, *, enforce_policy=True):
        """Estimate unsigned EVM gas in tinybars for owner diagnostics."""
        if self.clock() >= quote.expires or self.wall_clock() >= swap.deadline:
            raise RpcError("cannot estimate an expired swap")
        gas = quantity(self.rpc("eth_estimateGas", swap.transaction))
        price = quantity(self.rpc("eth_gasPrice"))
        if self.clock() >= quote.expires or self.wall_clock() >= swap.deadline:
            raise RpcError("swap expired during estimation")
        estimate = ceil_div(gas * price, WEIBARS_PER_TINYBAR)
        if estimate <= 0 or (enforce_policy and estimate > atomic(self.settings.fee_cap, HBAR_SCALE)):
            raise RpcError("relay fee estimate missing or above cap")
        if self.logger:
            self.logger.info("%s relay gas estimate %s HBAR (%s USDC at reserve ratio)",
                             swap.side, Decimal(estimate) / HBAR_SCALE, quote.liquidity.usdc_fee(estimate))
            self.logger.debug("gas=%d weibars_per_gas=%d tinybars=%d", gas, price, estimate)
        return estimate
