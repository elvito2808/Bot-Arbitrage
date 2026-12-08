"""Hedera native execution over a separately supplied, trusted transport.

No mainnet transport or authorization is supplied by the shipped Worker. Providers
must apply the passed receipt timeout, return consensus records, and never retry
submission under a new transaction identity.
"""

from dataclasses import dataclass
from hashlib import sha384
from threading import Lock
from typing import Protocol

from hiero_sdk_python.account.account_id import AccountId
from hiero_sdk_python.crypto.public_key import PublicKey
from hiero_sdk_python.hapi.services.transaction_pb2 import Transaction
from hiero_sdk_python.transaction.transaction_id import TransactionId

from .config import HBAR_SCALE, address, atomic, long_zero
from .evidence import DeploymentEvidence
from .execution import Fee, Receipt, Status, check_preflight, required_operations
from .native import sign_body, transaction_body, unsigned_transaction
from .opportunity import compare
from .rpc import RpcError


@dataclass(frozen=True)
class AccountObservation:
    account_id: str
    evm_address: str
    public_key: PublicKey
    block_hash: str
    usdc_associated: bool
    # Each entry carries the complete fixed, fractional and royalty fee results.
    # A missing entry or any nonempty fee schedule blocks this exact-volume route.
    token_fees: dict[str, tuple[tuple, tuple, tuple]]


@dataclass(frozen=True)
class NativeFeeEvidence:
    body_hash: str
    fee: Fee
    includes_native_service_and_gas: bool


@dataclass(frozen=True)
class ConsensusRecord:
    receipt: Receipt
    transaction_hash: str
    operation: str
    consensus_timestamp: int


def validate_record(record, expected_hash, operation, max_fee, hbar_units, usdc_limit):
    if (not isinstance(record, ConsensusRecord) or record.transaction_hash != expected_hash
            or record.operation != operation or type(record.consensus_timestamp) is not int
            or record.consensus_timestamp <= 0 or not isinstance(record.receipt, Receipt)):
        return None
    result = record.receipt
    if any(value is not None and (type(value) is not int or value < 0)
           for value in (result.actual_fee, result.hbar_units, result.usdc_units)):
        return None
    if (operation != "swap" or result.status != Status.SUCCESS) and (
        result.hbar_units or result.usdc_units
    ):
        return None
    if result.actual_fee is not None and result.actual_fee > max_fee:
        return None
    if result.hbar_units is not None and operation == "swap" and result.status == Status.SUCCESS:
        if result.hbar_units != hbar_units:
            return None
    if result.usdc_units is not None and operation == "swap" and result.status == Status.SUCCESS:
        if (not result.usdc_units or usdc_limit > 0 and result.usdc_units > usdc_limit
                or usdc_limit < 0 and result.usdc_units < -usdc_limit):
            return None
    return result

class NativePort(Protocol):
    def observe(self, account_id: str, block: str) -> AccountObservation: ...
    def gas_limit(self, swap, quote) -> int: ...
    def estimate(self, body_bytes: bytes, public_key: PublicKey) -> NativeFeeEvidence: ...
    def submit(self, transaction: Transaction) -> None: ...
    def record(self, transaction_id: str, timeout: int) -> ConsensusRecord | None: ...


class NativeExecutor:
    def __init__(self, dex, journal, port: NativePort, *, account_id, account_address,
                 node, deployment: DeploymentEvidence | None, key_export, authorize,
                 new_id=None, logger=None, trades=None):
        long_zero(account_id)
        long_zero(node)
        self.dex = dex
        self.journal = journal
        self.port = port
        self.account_id = account_id
        self.account_address = address(account_address)
        self.node = node
        self.deployment = deployment
        self._key_export = key_export
        self._authorize = authorize
        payer = AccountId.from_string(account_id)
        self._new_id = new_id or (lambda: TransactionId.generate(payer).to_string())
        self.logger = logger
        self.trades = trades
        self._lock = Lock()

    def pending(self):
        # Account scope prevents differently named Workers sharing a payer from
        # bypassing UNKNOWN, provided they share the durable journal.
        return self.journal.pending(self.account_id) or self.journal.pending("HBAR")

    def _lookup(self, transaction_id, timeout):
        expected_hash, operation, max_fee, hbar_units, usdc_limit = self.journal.identity(transaction_id)
        if not expected_hash or not operation or max_fee is None or hbar_units is None or usdc_limit is None:
            return None
        record = self.port.record(transaction_id, timeout)
        return validate_record(record, expected_hash, operation, max_fee, hbar_units, usdc_limit)

    def reconcile(self):
        scope = self.account_id if self.journal.pending(self.account_id) else "HBAR"
        result = self.journal.reconcile(scope, self._lookup, self.dex.settings.receipt_timeout)
        if result is not None:
            if self.logger:
                self.logger.info("Transaction %s result %s", result.transaction_id, result.status)
            if result.status != Status.UNKNOWN:
                if self.trades:
                    self.trades.info("Transaction %s %s fee=%s HBAR_units=%s USDC_units=%s",
                                     result.transaction_id, result.status, result.actual_fee,
                                     result.hbar_units, result.usdc_units)
                self.dex.balances(self.account_address)
        return result

    def require_authorization(self):
        if self._authorize() is not True:
            raise RpcError("Normal execution is not authorized")
        if self.deployment is None:
            raise RpcError("independent deployed code and ABI verification is required")

    def _observe(self, quote):
        if self.deployment is None:
            raise RpcError("independent deployed code and ABI verification is required")
        self.deployment.check(self.dex, quote.block)
        account = self.port.observe(self.account_id, quote.block)
        if (not isinstance(account, AccountObservation) or account.account_id != self.account_id
                or account.evm_address != self.account_address or account.block_hash != quote.block_hash
                or not isinstance(account.public_key, PublicKey)):
            raise RpcError("independent account identity and public key are unavailable")
        if not isinstance(account.token_fees, dict) or set(account.token_fees) != {
            self.dex.deployment.usdc, self.dex.deployment.whbar
        } or any(schedule != ((), (), ()) for schedule in account.token_fees.values()):
            raise RpcError("both HTS token fee schedules must be verified empty")
        return account

    def _fee(self, body_bytes, public_key):
        evidence = self.port.estimate(body_bytes, public_key)
        if (not isinstance(evidence, NativeFeeEvidence)
                or evidence.includes_native_service_and_gas is not True
                or evidence.body_hash != sha384(body_bytes).hexdigest()
                or not isinstance(evidence.fee, Fee)
                or evidence.fee.enforced_maximum_tinybars != atomic(self.dex.settings.fee_cap, HBAR_SCALE)):
            raise RpcError("complete native fee coverage for the transaction body is unavailable")
        return evidence.fee

    def _build(self, operations, swap, quote):
        transactions = {}
        # Fee evidence covers each exact node, ID, calldata and fee-cap combination.
        for operation in operations:
            gas = self.port.gas_limit(swap, quote) if operation == "swap" else None
            unsigned = unsigned_transaction(operation, self.dex, self.dex.deployment,
                                            self.account_id, swap, gas=gas)
            transaction_id = self._new_id()
            # Do not let an old or future provider transaction ID outlive the swap.
            try:
                tx_id = TransactionId.from_string(transaction_id)
            except (TypeError, ValueError, AttributeError):
                raise RpcError("invalid native transaction ID") from None
            if tx_id.valid_start is None or not 0 <= tx_id.valid_start.nanos < 10**9:
                raise RpcError("invalid native transaction timestamp")
            now = self.dex.wall_clock()
            start = tx_id.valid_start.seconds + tx_id.valid_start.nanos / 1e9
            if tx_id.valid_start.seconds < 1 or not now - 30 <= start <= now:
                raise RpcError("native transaction valid start is outside the current window")
            validity = swap.deadline - tx_id.valid_start.seconds - bool(tx_id.valid_start.nanos)
            body = transaction_body(unsigned, self.account_id, self.node, transaction_id, validity)
            transactions[operation] = (transaction_id, body.SerializeToString())
        return transactions

    def preview(self, side, quote, balances):
        """Read-only fee and balance preflight. Does not load the signing key."""
        account = self._observe(quote)
        swap = self.dex.prepare(side, quote, self.account_address)
        operations = required_operations(self.dex.settings, swap, balances, account.usdc_associated)
        drafts = self._build(operations, swap, quote)
        fees = {operation: self._fee(body, account.public_key) for operation, (_, body) in drafts.items()}
        self.dex.require_canonical(quote)
        return swap, account.usdc_associated, fees

    def execute(self, side, market_quote):
        """One explicit trade attempt. Reconcile a previous identity before any new send."""
        with self._lock:
            if self.pending():
                return self.reconcile()
            self.require_authorization()
            return self._execute(side, market_quote)

    def _execute(self, side, market_quote):
        settled = set()
        spent_bound = 0
        # At most association, allowance, then swap. Refresh state, fee evidence
        # and profitability after each confirmed prerequisite before proceeding.
        while True:
            quote = self.dex.quote()
            account = self._observe(quote)
            swap = self.dex.prepare(side, quote, self.account_address)
            balances = self.dex.balances(self.account_address, quote.block)
            operations = required_operations(self.dex.settings, swap, balances, account.usdc_associated)
            if settled.intersection(operations):
                raise RpcError("confirmed prerequisite is not reflected in current state")
            transactions = self._build(operations, swap, quote)
            fees = {operation: self._fee(body, account.public_key) for operation, (_, body) in transactions.items()}
            check_preflight(self.dex.settings, swap, balances, account.usdc_associated, fees)
            future_cost = sum(fee.enforced_maximum_tinybars for fee in fees.values())
            opportunity = compare(quote, swap, market_quote(quote.hbar_units),
                                  spent_bound + future_cost, self.dex.clock())
            if opportunity.profit <= self.dex.settings.profit_threshold:
                raise RpcError("fee-aware opportunity is below the Worker threshold")

            operation = operations[0]
            transaction_id, body = transactions[operation]
            self.dex.require_canonical(quote)
            self.require_authorization()
            try:
                packet, fingerprint, kind = sign_body(body, account.public_key, self._key_export())
            except Exception:
                # A loader or SDK error may contain private key material.
                raise RpcError("native key loading, matching or signing failed") from None
            self.dex.require_current(quote, swap)
            if self.dex.clock() >= opportunity.expires:
                raise RpcError("market opportunity expired before submission")
            self.require_authorization()
            self.journal.begin(self.account_id, transaction_id, fingerprint=fingerprint,
                               operation=operation, max_fee=fees[operation].enforced_maximum_tinybars,
                               hbar_units=quote.hbar_units,
                               usdc_limit=swap.usdc_limit if side == "BUY" else -swap.usdc_limit)
            if self.logger:
                self.logger.info("%s %s transaction %s", kind, operation, transaction_id)
            try:
                self.port.submit(packet)
            except Exception:
                # An exception or unrecognized precheck does not prove non-submission.
                if self.logger:
                    self.logger.warning("Submission outcome uncertain for %s", transaction_id)
            result = self.reconcile()
            if operation == "swap" or result is None or result.status != Status.SUCCESS:
                return result
            settled.add(operation)
            spent_bound += max(result.actual_fee or 0, fees[operation].enforced_maximum_tinybars)
