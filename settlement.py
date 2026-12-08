"""Provider contract and validation for attributed account movements."""

from collections import defaultdict
from dataclasses import asdict, dataclass
from decimal import Decimal

from arbitrage import _fresh, _money
from balance_manager import Resource

ZERO = Decimal(0)


@dataclass(frozen=True)
class Position:
    available: Decimal
    held: Decimal
    cursor: int


@dataclass(frozen=True)
class Observation:
    positions: dict[Resource, Position]
    observed: float
    expires: float
    source: str
    authoritative: bool

    def validate(self, resources, now=None):
        if (self.authoritative is not True or not isinstance(self.source, str) or not self.source.strip()
                or self.positions.keys() != resources
                or (now is not None and not _fresh(self.observed, self.expires, now))
                or any(not isinstance(p, Position) or not _money(p.available) or not _money(p.held)
                       or type(p.cursor) is not int or p.cursor < 0 for p in self.positions.values())):
            raise ValueError("incomplete or stale authoritative account observation")
        return self

    def record(self):
        return {"positions": [[asdict(key), str(p.available), str(p.held), p.cursor]
                              for key, p in self.positions.items()],
                "observed": self.observed, "expires": self.expires, "source": self.source,
                "authoritative": self.authoritative}

    @classmethod
    def read(cls, evidence):
        return cls({Resource(**key): Position(Decimal(available), Decimal(held), cursor)
                    for key, available, held, cursor in evidence["positions"]},
                   evidence["observed"], evidence["expires"], evidence["source"], evidence["authoritative"])


@dataclass(frozen=True)
class Movement:
    resource: Resource
    cursor: int
    available: Decimal
    held: Decimal
    reference: str
    action: tuple[str, str] | None = None

    def record(self):
        return [asdict(self.resource), self.cursor, str(self.available), str(self.held),
                self.reference, self.action]


@dataclass(frozen=True)
class Attribution:
    after: Observation
    movements: tuple[Movement, ...]
    complete: bool


def reconcile(before, intervals, result, floors, now):
    """Verify a complete ledger window, including activity unrelated to this trade.

    The independently vetted provider supplies canonical source cursors, complete
    movement history and explicit external references. It must normalize venue
    records to this contract. It cannot infer attribution from balance differences.
    """
    resources = before.positions.keys()
    if not isinstance(result, Attribution) or result.complete is not True:
        raise ValueError("complete movement attribution required")
    after = result.after.validate(resources, now)
    if after.source != before.source:
        raise ValueError("account observation source changed")
    expected = {}
    checkpoints = {}
    references = {}
    for identity, observation, actual in intervals:
        observation.validate(resources)
        if identity in expected or observation.source != before.source:
            raise ValueError("duplicate action or different observation source")
        if not actual.deltas and (actual.net or actual.cash or any(amount for _, amount in actual.fees)):
            raise ValueError("canonical action deltas missing")
        references[identity] = actual.venue_id
        expected[identity] = defaultdict(Decimal)
        for key, amount in actual.deltas:
            if key not in resources:
                raise ValueError("untracked action resource")
            expected[identity][key] += amount
        checkpoints[identity] = observation.positions

    grouped = defaultdict(list)
    attributed = defaultdict(lambda: defaultdict(Decimal))
    held = defaultdict(lambda: defaultdict(Decimal))
    seen = set()
    for item in result.movements:
        key = item.resource
        if (key not in resources or type(item.cursor) is not int
                or not before.positions[key].cursor < item.cursor <= after.positions[key].cursor
                or not isinstance(item.reference, str) or not item.reference.strip()
                or not all(isinstance(v, Decimal) and v.is_finite() for v in (item.available, item.held))
                or (key, item.cursor) in seen):
            raise ValueError("invalid or duplicate account movement")
        seen.add((key, item.cursor))
        grouped[key].append(item)
        if item.action is not None:
            if (item.action not in expected or item.reference != references[item.action]
                    or item.cursor <= checkpoints[item.action][key].cursor):
                raise ValueError("movement does not follow its action observation")
            attributed[item.action][key] += item.available + item.held
            held[item.action][key] += item.held

    for identity, changes in expected.items():
        observed = attributed[identity]
        if (any(observed.get(key, ZERO) != changes.get(key, ZERO) for key in observed.keys() | changes.keys())
                or any(held[identity].values())):
            raise ValueError("action amounts or outstanding holds do not reconcile")

    for key, opening in before.positions.items():
        final = after.positions[key]
        points = [positions[key] for positions in checkpoints.values()] + [final]
        cursors = [opening.cursor, *(point.cursor for point in points)]
        if cursors != sorted(cursors):
            raise ValueError("observation cursor outside reconciled window")
        movements = sorted(grouped[key], key=lambda item: item.cursor)
        available, on_hold, index = opening.available, opening.held, 0
        for point in sorted(points, key=lambda p: p.cursor):
            while index < len(movements) and movements[index].cursor <= point.cursor:
                item = movements[index]
                available += item.available
                on_hold += item.held
                index += 1
                if min(available, on_hold) < 0:
                    raise ValueError("impossible intermediate account balance")
            if (available, on_hold) != (point.available, point.held):
                raise ValueError("account observations contradict attributed movements")
        if final.available < floors.get(key, ZERO):
            raise ValueError("protected available balance not established")
    return {"after": after.record(), "movements": [item.record() for item in result.movements],
            "complete": True}
