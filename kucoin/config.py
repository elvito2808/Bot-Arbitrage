"""Classic Spot endpoints and owner-approved defaults."""

from dataclasses import dataclass
from decimal import Decimal

SYMBOLS = {"METIS-USDT": Decimal("50")}
# Public pricing support is deliberately wider than the existing live order
# allowlist and legacy default subscription until the coordinator is integrated.
PUBLIC_ONLY = {"ORBS-USDT": Decimal("10000"), "POL-USDT": Decimal("0.5")}
EXECUTION_SYMBOLS = frozenset(SYMBOLS) | {"ORBS-USDT"}


def public_symbol(name):
    return isinstance(name, str) and (name in SYMBOLS or name in PUBLIC_ONLY)

TOPIC = "/spotMarket/level2Depth50:"
API_HOST = "api.kucoin.com"
WS_HOST = "ws-api-spot.kucoin.com"


@dataclass(frozen=True)
class Settings:
    fee: Decimal = Decimal("0.001")
    slippage: Decimal = Decimal("0.0001")
    freshness: int = 5
    interval: int = 10
    balance_interval: int = 300
    receipt_timeout: int = 30
    timeout: int = 5
    ipv4: bool = True

    def __post_init__(self):
        for value in (self.fee, self.slippage):
            if not isinstance(value, Decimal) or not value.is_finite() or not 0 <= value < 1:
                raise ValueError("invalid KuCoin fee or slippage")
        for value in (self.freshness, self.interval, self.balance_interval, self.receipt_timeout, self.timeout):
            if type(value) is not int or value <= 0:
                raise ValueError("invalid KuCoin time interval")
        if type(self.ipv4) is not bool:
            raise ValueError("invalid IPv4 setting")
