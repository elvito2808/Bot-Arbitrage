"""Swap preflight and durable transaction reconciliation.

The execution interface requires an independently validated native fee and
submission adapter. The shipped RPC diagnostics do not provide that adapter.
"""

from contextlib import closing
from dataclasses import dataclass
from enum import StrEnum
import sqlite3

from .config import HBAR_SCALE, USDC_SCALE, WEIBARS_PER_TINYBAR, atomic
from .rpc import RpcError


class Status(StrEnum):
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class Receipt:
    transaction_id: str
    status: Status
    actual_fee: int | None = None
    hbar_units: int | None = None
    usdc_units: int | None = None


@dataclass(frozen=True)
class Fee:
    estimated_tinybars: int
    enforced_maximum_tinybars: int


def check_preflight(settings, swap, balances, associated, fees):
    """Check all prerequisite operations and retain the worst-case native fees."""
    if swap.side not in ("BUY", "SELL"):
        raise ValueError("invalid swap direction")
    allowance_cap = atomic(settings.allowance_cap, USDC_SCALE)
    prerequisites = []
    if not associated:
        prerequisites.append("associate_usdc")
    if swap.side == "BUY":
        if swap.usdc_limit > allowance_cap or balances.usdc_allowance > allowance_cap:
            raise RpcError("USDC amount or existing allowance exceeds the cap")
        if balances.usdc_units < swap.usdc_limit:
            raise RpcError("insufficient USDC for buy limit")
        if balances.usdc_allowance < swap.usdc_limit:
            prerequisites.append("approve_usdc")
    operations = (*prerequisites, "swap")
    if set(fees) != set(operations):
        raise RpcError("missing native fees or fees for unexpected operations")
    cap = atomic(settings.fee_cap, HBAR_SCALE)
    reserved_fees = 0
    for operation in operations:
        fee = fees[operation]
        if (type(fee.estimated_tinybars) is not int
                or type(fee.enforced_maximum_tinybars) is not int
                or not 0 < fee.estimated_tinybars <= fee.enforced_maximum_tinybars <= cap):
            raise RpcError("native fee estimate or enforceable maximum is invalid")
        reserved_fees += fee.enforced_maximum_tinybars
    required = atomic(settings.reserve, HBAR_SCALE) + reserved_fees
    if swap.side == "SELL":
        native, remainder = divmod(int(swap.transaction["value"], 16), WEIBARS_PER_TINYBAR)
        if remainder or not native:
            raise RpcError("sell amount must be positive whole tinybars")
        required += native
    if balances.hbar_units < required:
        raise RpcError("insufficient HBAR after reserve and maximum fees")
    return operations


class TransactionJournal:
    """Hold one in-flight transaction per Worker across retries and restarts."""

    def __init__(self, path):
        self.path = path
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS transactions (
                    id TEXT PRIMARY KEY, worker TEXT NOT NULL, status TEXT NOT NULL
                )
            """)
            db.execute("""
                CREATE UNIQUE INDEX IF NOT EXISTS pending_worker
                ON transactions(worker) WHERE status = 'UNKNOWN'
            """)

    def pending(self, worker):
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute(
                "SELECT id FROM transactions WHERE worker = ? AND status = 'UNKNOWN'", (worker,)
            ).fetchone()
        return row[0] if row else None

    def begin(self, worker, transaction_id):
        if not worker or not transaction_id:
            raise ValueError("Worker and native transaction ID are required")
        try:
            with closing(sqlite3.connect(self.path)) as db, db:
                db.execute("INSERT INTO transactions VALUES (?, ?, 'UNKNOWN')",
                           (transaction_id, worker))
        except sqlite3.IntegrityError:
            raise RpcError("unresolved or previously used transaction ID") from None

    def reconcile(self, worker, lookup, timeout):
        transaction_id = self.pending(worker)
        if transaction_id is None:
            return None
        try:
            receipt = lookup(transaction_id, timeout)
        except (TimeoutError, RpcError):
            receipt = None
        if (not isinstance(receipt, Receipt) or receipt.transaction_id != transaction_id
                or receipt.status not in (Status.SUCCESS, Status.FAILED)):
            return Receipt(transaction_id, Status.UNKNOWN)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE transactions SET status = ? WHERE id = ? AND status = 'UNKNOWN'",
                       (receipt.status, transaction_id))
        return receipt
