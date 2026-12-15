"""NetSwap Worker policy and independently corroborated deployment inputs."""

from dataclasses import dataclass
from decimal import Decimal
import re

from dex.saucerswap.config import Settings as WorkerSettings, address, atomic

CHAIN_ID = 1088
NATIVE_SCALE = 10**18
STABLE_SCALE = 10**6
ROUTER = "0x1e876cce41b7b844fde09e38fa1cf00f213bff56"
FACTORY = "0x70f51d68d16e8f9e418441280342bd43ac9dff9f"
METIS = "0xdeaddeaddeaddeaddeaddeaddeaddeaddead0000"
M_USDT = "0xbb06dca3ae6887fabf931640f67cab3e3a16f4dc"
# CREATE2 with the pair init-code hash published in NetSwapRouter.sol.
PAIR = "0x3d60afecf67e6ba950b499137a72478b2ca7c5a1"
M_USDC = "0xea32a96608495e54156ae48931a7c20f0dcc1a21"
USDC_PAIR = "0x5ae3ee7fbb3cb28c17e7adc3a6ae605ae2465091"
GAS_PRICE_ORACLE = "0x420000000000000000000000000000000000000f"
SHANGHAI_BLOCK = 18_118_000


@dataclass(frozen=True)
class Settings(WorkerSettings):
    balance_interval: int = 1800
    amount: Decimal = Decimal("50")
    fee_cap: Decimal = Decimal("0.01")
    reserve: Decimal = Decimal("1")

    def __post_init__(self):
        # Native precision
        # differs from Hedera's tinybar representation.
        if not native_units(self.amount) or not native_units(self.fee_cap):
            raise ValueError("METIS volume and fee cap must be positive")
        native_units(self.reserve)
        self.validate_execution()
        atomic(self.profit_threshold, STABLE_SCALE)
        atomic(self.allowance_cap, STABLE_SCALE)
        for seconds in (self.interval, self.quote_validity, self.deadline,
                        self.receipt_timeout, self.balance_interval):
            if type(seconds) is not int or seconds <= 0:
                raise ValueError("time intervals must be positive integer seconds")
        if type(self.slippage_bps) is not int or not 0 <= self.slippage_bps < 10000:
            raise ValueError("slippage must be between 0 and 9999 basis points")
        if type(self.enabled) is not bool or self.log_level not in {"INFO", "DEBUG"}:
            raise ValueError("invalid Worker controls")


def native_units(value):
    if not isinstance(value, Decimal) or not value.is_finite() or not 0 <= value < 2**112:
        raise ValueError("invalid METIS amount")
    numerator, denominator = value.as_integer_ratio()
    result, remainder = divmod(numerator * NATIVE_SCALE, denominator)
    if remainder or result >= 2**112:
        raise ValueError("invalid METIS precision or range")
    return result


@dataclass(frozen=True)
class Deployment:
    pair: str
    router_hash: str
    factory_hash: str
    pair_hash: str
    metis_hash: str
    stable_hash: str
    usdc_pair_hash: str | None = None
    usdc_token_hash: str | None = None

    def __post_init__(self):
        object.__setattr__(self, "pair", address(self.pair))
        if self.pair in {ROUTER, FACTORY, METIS, M_USDT, "0x" + "0" * 40}:
            raise ValueError("invalid fixed-pair address")
        extra = (self.usdc_pair_hash, self.usdc_token_hash)
        if any(value is not None for value in extra) and not all(
                isinstance(value, str) and re.fullmatch(r"0x[0-9a-f]{64}", value) for value in extra):
            raise ValueError("both m.USDC runtime hashes are required")
        if any(not isinstance(value, str) or not re.fullmatch(r"0x[0-9a-f]{64}", value)
               for _, value in self.contracts()):
            raise ValueError("independent deployment runtime hashes are required")

    def contracts(self):
        return ((ROUTER, self.router_hash), (FACTORY, self.factory_hash),
                (self.pair, self.pair_hash), (METIS, self.metis_hash), (M_USDT, self.stable_hash))
