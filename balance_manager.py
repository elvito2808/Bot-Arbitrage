"""Process-local reservation and offline admission contracts for future execution."""

from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from threading import Lock
from time import monotonic

from arbitrage import _fresh, _money


@dataclass(frozen=True)
class Resource:
    venue: str
    account: str
    network: str
    asset: str

    def __post_init__(self):
        fields = (self.venue, self.account, self.network, self.asset)
        if any(not isinstance(value, str) or not value.strip() for value in fields):
            raise ValueError("canonical resource identity is required")
        for field in ("venue", "network", "asset"):
            object.__setattr__(self, field, getattr(self, field).strip().upper())
        account = self.account.strip()
        object.__setattr__(self, "account", account.lower() if account.startswith(("0x", "0X")) else account)
        if self.venue == "KUCOIN" and self.network != "CLASSIC-SPOT":
            raise ValueError("KuCoin resources use the account's Classic Spot scope")


@dataclass(frozen=True)
class Requirement:
    resource: Resource
    principal: Decimal
    maximum_fee: Decimal
    protected: Decimal


def startup_admitted(inspect):
    """Require complete, resolved evidence from all existing journal families.

    The injected inspector supplies a global decision. Any unknown scope blocks
    admission globally. An absent file cannot itself attest a clean account.
    """
    try:
        evidence = inspect()
        return (isinstance(evidence, dict) and set(evidence) == {"saucerswap", "netswap", "kucoin"}
                and all(status == "complete_resolved" for status in evidence.values()))
    except Exception:
        return False


@dataclass
class _Hold:
    owner: str
    requirements: dict
    expires: float
    state: str = "reserved"


class BalanceManager:
    """Atomic in-memory holds. Callers must enforce single process ownership."""

    def __init__(self, inspect=None, *, clock=monotonic):
        self._admitted = startup_admitted(inspect) if inspect is not None else False
        self._clock = clock
        self._lock = Lock()
        self._ticket = None
        self._observations = {}
        self._holds = {}

    def begin_refresh(self):
        """Obtain a generation before reading balances outside the manager."""
        with self._lock:
            self._ticket = (object(), self._clock())
            return self._ticket

    def publish(self, ticket, available, expires):
        """Replace the verified balance set. Omitted resources become unknown."""
        values = dict(available)
        if any(not isinstance(key, Resource) or not _money(value) for key, value in values.items()):
            raise ValueError("invalid available balance")
        with self._lock:
            if ticket is None or ticket is not self._ticket:
                return False
            self._ticket = None
            started = ticket[1]
            if not _fresh(started, expires, self._clock()):
                return False
            self._observations = {key: (Fraction(value), started, expires) for key, value in values.items()}
            return True

    def invalidate(self, resources):
        with self._lock:
            self._invalidate(resources)

    def _invalidate(self, resources):
        self._ticket = None
        for key in resources:
            self._observations.pop(key, None)

    def reserve(self, identity, owner, requirements, expires):
        if any(not isinstance(item, str) or not item.strip() for item in (identity, owner)):
            raise ValueError("reservation ID and owner are required")
        needed = {}
        for entry in requirements:
            if (not isinstance(entry, Requirement) or not isinstance(entry.resource, Resource)
                    or not all(_money(value) for value in (entry.principal, entry.maximum_fee, entry.protected))):
                raise ValueError("principal, fee bound and reserve require finite nonnegative Decimal evidence")
            debit, protected = needed.get(entry.resource, (Fraction(0), Fraction(0)))
            needed[entry.resource] = (debit + Fraction(entry.principal) + Fraction(entry.maximum_fee),
                                      max(protected, Fraction(entry.protected)))
        with self._lock:
            now = self._clock()
            self._expire(now)
            if not self._admitted or not needed or not _fresh(now, expires, now):
                return False
            existing = self._holds.get(identity)
            if existing is not None:
                return (existing.owner == owner and existing.requirements == needed
                        and existing.expires == expires and existing.state in {"reserved", "dispatched"})
            for key, (debit, protected) in needed.items():
                frame = self._observations.get(key)
                if frame is None or not _fresh(frame[1], frame[2], now):
                    return False
                for hold in self._holds.values():
                    if hold.state in {"reserved", "dispatched"} and key in hold.requirements:
                        held, floor = hold.requirements[key]
                        debit += held
                        protected = max(protected, floor)
                if debit + protected > frame[0]:
                    return False
            self._holds[identity] = _Hold(owner, needed, expires)
            return True

    def _expire(self, now):
        for hold in self._holds.values():
            if hold.state == "reserved" and now >= hold.expires:
                hold.state = "expired"

    def dispatch(self, identity, owner):
        with self._lock:
            now = self._clock()
            self._expire(now)
            hold = self._holds.get(identity)
            if hold is None or hold.owner != owner or hold.state != "reserved":
                return False
            for key in hold.requirements:
                frame = self._observations.get(key)
                if frame is None or not _fresh(frame[1], frame[2], now):
                    return False
                debits, floors = zip(*(other.requirements[key] for other in self._holds.values()
                                       if other.state in {"reserved", "dispatched"} and key in other.requirements))
                if sum(debits) + max(floors) > frame[0]:
                    return False
            hold.state = "dispatched"
            return True

    def cancel(self, identity, owner):
        with self._lock:
            self._expire(self._clock())
            hold = self._holds.get(identity)
            if hold is None or hold.owner != owner or hold.state != "reserved":
                return False
            hold.state = "cancelled"
            return True

    def settle(self, identity, owner, outcome, *, reconciled=False):
        """A definitive reconciled outcome requires a subsequent fresh balance."""
        with self._lock:
            hold = self._holds.get(identity)
            if hold is None or hold.owner != owner or hold.state != "dispatched":
                return False
            if outcome in {"unknown", "timeout", "partial"}:
                return True
            if outcome not in {"success", "failure"} or reconciled is not True:
                return False
            self._invalidate(hold.requirements)
            hold.state = outcome
            return True
