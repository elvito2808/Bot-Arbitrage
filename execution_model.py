"""Bounded plans and actual settlement shared by the integrated execution adapters."""

from dataclasses import asdict, dataclass
from decimal import Decimal
import re

from balance_manager import Requirement, Resource

ZERO = Decimal(0)


@dataclass(frozen=True)
class Policy:
    amount: Decimal
    threshold: Decimal
    max_loss: Decimal
    retries: int
    timeout: int = 30
    settings: tuple[tuple[str, str], ...] = ()

    def __post_init__(self):
        if (not all(isinstance(v, Decimal) and v.is_finite() and v >= 0
                    for v in (self.amount, self.threshold, self.max_loss))
                or not self.amount or type(self.retries) is not int or not 0 <= self.retries <= 3
                or type(self.timeout) is not int or not 0 < self.timeout <= 30):
            raise ValueError("invalid execution settings")

    def record(self):
        return {k: str(v) if isinstance(v, Decimal) else v for k, v in asdict(self).items()}


@dataclass(frozen=True)
class Actual:
    status: str
    net: Decimal
    cash: Decimal
    extra_cost: Decimal
    debits: tuple[tuple[Resource, Decimal], ...]
    fees: tuple[tuple[str, Decimal], ...]
    venue_id: str

    def __post_init__(self):
        if (self.status not in {"success", "failed", "partial"} or not re.fullmatch(r"[\w@.:+-]{1,160}", self.venue_id)
                or not all(isinstance(value, Decimal) and value.is_finite() for value in (
                    self.net, self.cash, self.extra_cost, *(x for _, x in self.debits), *(x for _, x in self.fees)
                )) or min(self.net, self.extra_cost, *(x for _, x in self.debits), *(x for _, x in self.fees)) < 0
                or any(not isinstance(key, Resource) for key, _ in self.debits)):
            raise ValueError("invalid actual settlement")

    @property
    def pnl(self):
        return self.cash - self.extra_cost

    def record(self):
        return {"status": self.status, "net": str(self.net), "cash": str(self.cash),
                "extra_cost": str(self.extra_cost), "debits": [(asdict(key), str(value)) for key, value in self.debits],
                "fees": [(asset, str(value)) for asset, value in self.fees], "venue_id": self.venue_id}

    @classmethod
    def read(cls, record):
        return cls(record["status"], Decimal(record["net"]), Decimal(record["cash"]),
                   Decimal(record["extra_cost"]),
                   tuple((Resource(**key), Decimal(value)) for key, value in record["debits"]),
                   tuple((asset, Decimal(value)) for asset, value in record["fees"]), record["venue_id"])


@dataclass(frozen=True)
class PreparedAction:
    identity: str
    proof: dict
    send: object


@dataclass(frozen=True)
class Plan:
    operation: str
    net: Decimal
    cash_floor: Decimal
    requirements: tuple[Requirement, ...]
    expires: float
    current: object
    prepare: object
    affected: tuple[Resource, ...] = ()
