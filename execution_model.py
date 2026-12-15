"""Bounded plans and actual settlement shared by the integrated execution adapters."""

from dataclasses import asdict, dataclass, field
from decimal import Decimal
from enum import StrEnum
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
class FeeValue:
    asset: str
    maximum_rate: Decimal
    source: str
    observed: float
    expires: float
    quality: str
    independent: bool
    exact_rate: Decimal | None = None

    def __post_init__(self):
        if (not isinstance(self.source, str) or not re.fullmatch(r"[\w.:-]{1,120}", self.source)
                or self.independent is not True or self.quality not in {"bounded", "exact"}
                or not isinstance(self.maximum_rate, Decimal) or not self.maximum_rate.is_finite()
                or self.maximum_rate <= 0
                or (self.quality == "exact" and (not isinstance(self.exact_rate, Decimal)
                    or not self.exact_rate.is_finite() or not 0 < self.exact_rate <= self.maximum_rate))
                or (self.quality == "bounded" and self.exact_rate is not None)):
            raise ValueError("independently evidenced fee valuation required")

    def record(self):
        return asdict(self) | {"maximum_rate": str(self.maximum_rate),
                               "exact_rate": None if self.exact_rate is None else str(self.exact_rate)}

    @classmethod
    def read(cls, record):
        return cls(**(record | {"maximum_rate": Decimal(record["maximum_rate"]),
                                "exact_rate": None if record["exact_rate"] is None else Decimal(record["exact_rate"])}))


@dataclass(frozen=True)
class Actual:
    status: str
    net: Decimal
    cash: Decimal
    extra_cost: Decimal
    debits: tuple[tuple[Resource, Decimal], ...]
    fees: tuple[tuple[str, Decimal], ...]
    venue_id: str
    credits: tuple[tuple[Resource, Decimal], ...] = ()
    valuation: FeeValue | None = None
    cash_valuation: FeeValue | None = None

    def __post_init__(self):
        if (self.status not in {"success", "failed", "partial"} or not re.fullmatch(r"[\w@.:+-]{1,160}", self.venue_id)
                or not all(isinstance(value, Decimal) and value.is_finite() for value in (
                    self.net, self.cash, self.extra_cost, *(x for _, x in self.debits + self.credits), *(x for _, x in self.fees)
                )) or min(self.net, self.extra_cost, *(x for _, x in self.debits + self.credits), *(x for _, x in self.fees)) < 0
                or any(not isinstance(key, Resource) for key, _ in self.debits + self.credits)):
            raise ValueError("invalid actual settlement")

        if self.cash_valuation is not None:
            rate = self.cash_valuation
            amount = sum(value for resource, value in self.deltas if resource.asset == rate.asset)
            if rate.quality != "exact" or amount * rate.exact_rate != self.cash:
                raise ValueError("stable asset cash valuation does not reconcile")
        if self.extra_cost and self.valuation is None:
            raise ValueError("fee valuation evidence missing")
        if self.valuation is not None:
            units = sum(amount for asset, amount in self.fees if asset == self.valuation.asset)
            if (units * self.valuation.maximum_rate != self.extra_cost
                    or sum(amount for key, amount in self.debits if key.asset == self.valuation.asset) < units):
                raise ValueError("fee asset or valuation does not reconcile")

    @property
    def pnl(self):
        return self.cash - self.extra_cost

    @property
    def deltas(self):
        return self.credits + tuple((key, -value) for key, value in self.debits)

    @property
    def realized(self):
        if self.valuation is None and any(asset == "METIS" and fee for asset, fee in self.fees):
            return None
        if self.extra_cost == 0:
            return self.cash
        if self.valuation is None or self.valuation.quality != "exact":
            return None
        units = sum(amount for asset, amount in self.fees if asset == self.valuation.asset)
        return self.cash - units * self.valuation.exact_rate

    def record(self):
        return {"status": self.status, "net": str(self.net), "cash": str(self.cash),
                "extra_cost": str(self.extra_cost), "debits": [(asdict(key), str(value)) for key, value in self.debits],
                "fees": [(asset, str(value)) for asset, value in self.fees], "venue_id": self.venue_id,
                "credits": [(asdict(key), str(value)) for key, value in self.credits],
                "valuation": self.valuation.record() if self.valuation else None,
                "cash_valuation": self.cash_valuation.record() if self.cash_valuation else None}

    @classmethod
    def read(cls, record):
        return cls(record["status"], Decimal(record["net"]), Decimal(record["cash"]),
                   Decimal(record["extra_cost"]),
                   tuple((Resource(**key), Decimal(value)) for key, value in record["debits"]),
                   tuple((asset, Decimal(value)) for asset, value in record["fees"]), record["venue_id"],
                   tuple((Resource(**key), Decimal(value)) for key, value in record["credits"]),
                   FeeValue.read(record["valuation"]) if record["valuation"] else None,
                   FeeValue.read(record["cash_valuation"]) if record.get("cash_valuation") else None)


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
    display_price: Decimal | None = field(default=None, compare=False, repr=False)


class Status(StrEnum):
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    UNKNOWN = "UNKNOWN"
