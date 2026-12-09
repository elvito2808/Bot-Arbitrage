"""SaucerSwap deployment selections and HBAR Worker defaults."""

from dataclasses import dataclass
from decimal import Decimal
import re
from urllib.parse import urlsplit


CHAIN_ID = 295
HTS_SYSTEM_CONTRACT = "0x0000000000000000000000000000000000000167"
HTS_SUCCESS = 22
HBAR_SCALE = 10**8
USDC_SCALE = 10**6
WEIBARS_PER_TINYBAR = 10**10


def address(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"0x[0-9a-fA-F]{40}", value):
        raise ValueError("invalid EVM address")
    return value.lower()


def long_zero(entity_id: str) -> str:
    if not re.fullmatch(r"0\.0\.[0-9]+", entity_id):
        raise ValueError("expected Hedera 0.0 entity ID")
    number = int(entity_id.rsplit(".", 1)[1])
    if not 0 < number < 2**64:
        raise ValueError("Hedera entity number outside supported range")
    return f"0x{number:040x}"


def atomic(amount: Decimal, scale: int) -> int:
    if not isinstance(amount, Decimal) or not amount.is_finite() or amount < 0:
        raise ValueError("expected finite nonnegative Decimal")
    numerator, denominator = amount.as_integer_ratio()
    units, remainder = divmod(numerator * scale, denominator)
    if remainder or units >= 2**63:
        raise ValueError("amount outside supported range or precision")
    return units


@dataclass(frozen=True)
class Deployment:
    router: str = "0.0.3045981"
    factory: str = "0.0.1062784"
    whbar: str = "0.0.1456986"
    usdc: str = "0.0.456858"
    pool: str = "0.0.1462797"
    pool_evm: str = "0xdb34c1ef944883f0e5a2fc18b6c1978b088bd31d"

    def __post_init__(self):
        entities = (self.router, self.factory, self.whbar, self.usdc, self.pool)
        ids = tuple(map(long_zero, entities))
        if len(set(ids)) != len(ids) or address(self.pool_evm) in ids[:-1]:
            raise ValueError("deployment IDs must be distinct")


@dataclass(frozen=True)
class Settings:
    amount: Decimal = Decimal("10000")
    profit_threshold: Decimal = Decimal("0.15")
    interval: int = 10
    quote_validity: int = 5
    deadline: int = 30
    receipt_timeout: int = 30
    balance_interval: int = 300
    slippage_bps: int = 1
    allowance_cap: Decimal = Decimal("5000")
    fee_cap: Decimal = Decimal("1")
    reserve: Decimal = Decimal("10")
    enabled: bool = True
    log_level: str = "INFO"
    max_loss: Decimal = Decimal("0.15")
    second_leg_retries: int = 3

    def __post_init__(self):
        if not atomic(self.amount, HBAR_SCALE) or not atomic(self.fee_cap, HBAR_SCALE):
            raise ValueError("amount and fee cap must be positive")
        self.validate_execution()
        atomic(self.profit_threshold, USDC_SCALE)
        atomic(self.allowance_cap, USDC_SCALE)
        atomic(self.reserve, HBAR_SCALE)
        for seconds in (self.interval, self.quote_validity, self.deadline,
                        self.receipt_timeout, self.balance_interval):
            if type(seconds) is not int or seconds <= 0:
                raise ValueError("time intervals must be positive integer seconds")
        if type(self.slippage_bps) is not int or not 0 <= self.slippage_bps < 10000:
            raise ValueError("slippage must be between 0 and 9999 basis points")
        if type(self.enabled) is not bool or self.log_level not in {"INFO", "DEBUG"}:
            raise ValueError("invalid Worker controls")

    def validate_execution(self):
        atomic(self.max_loss, USDC_SCALE)
        if type(self.second_leg_retries) is not int or not 0 <= self.second_leg_retries <= 3:
            raise ValueError("second leg retry count must be between zero and three")


def https_rpc(value: str) -> str:
    try:
        parts = urlsplit(value)
        valid = parts.scheme == "https" and parts.hostname and not parts.fragment
        _ = parts.port
    except ValueError:
        valid = False
    if not valid:
        raise ValueError("configure a valid HTTPS RPC URL")
    return value
