"""Fee planning, local EVM signing and durable reconciliation for injected transports.

The read-only Simulation entry point never constructs a signing transport.
"""

from contextlib import closing
from dataclasses import asdict, dataclass
from decimal import Decimal
from hashlib import sha256
import json
from math import isfinite
import os
import sqlite3
from threading import Lock
from typing import Protocol

from eth_account import Account

from execution_model import Status
from arbitrage import MarketQuote
from rpc import RpcError

from .client import contract
from .config import CHAIN_ID, M_USDT, ROUTER, STABLE_SCALE, address, atomic, native_units


@dataclass(frozen=True)
class Fee:
    gas: int
    gas_price: int
    l1_estimate: int
    l1_maximum: int | None
    intent_hash: str
    block_hash: str

    @property
    def maximum(self):
        return self.gas * self.gas_price + self.l1_maximum


@dataclass(frozen=True)
class Plan:
    steps: tuple
    maximum: int
    profit: Decimal
    expires: float


def intent_hash(intent, wallet, nonce):
    data = asdict(intent) | {"data": intent.data.hex(), "wallet": wallet, "nonce": nonce, "chain": CHAIN_ID}
    return sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def require_bounded_fee(fee, intent, wallet, nonce, quote, fee_cap):
    if (not isinstance(fee, Fee) or fee.intent_hash != intent_hash(intent, wallet, nonce)
            or fee.block_hash != quote.block_hash
            or any(type(value) is not int for value in (fee.gas, fee.gas_price, fee.l1_estimate, fee.l1_maximum))
            or fee.gas < 21000 or fee.gas_price <= 0 or not 0 <= fee.l1_estimate <= fee.l1_maximum
            or not 0 < fee.maximum <= fee_cap):
        raise RpcError("complete bounded L2 and L1 fees unavailable or above cap")


@dataclass(frozen=True)
class NonceEvidence:
    wallet: str
    chain: int
    block_hash: str
    confirmed: int
    pending: int


def verified_nonce(port, wallet, quote, previous=None):
    observer = getattr(port, "nonce_evidence", None)
    evidence = observer(wallet, quote) if observer else None
    if (not isinstance(evidence, NonceEvidence) or evidence.wallet != wallet
            or evidence.chain != CHAIN_ID or evidence.block_hash != quote.block_hash
            or type(evidence.confirmed) is not int or type(evidence.pending) is not int
            or not 0 <= evidence.confirmed < 2**64 - 2 or (evidence.pending != evidence.confirmed and not (
                previous == evidence.confirmed and evidence.pending == previous + 1))):
        raise RpcError("canonical nonce ownership is unavailable or ambiguous")
    return evidence


def bounded_steps(dex, side, quote, wallet, balances, estimate, nonce, *, direct=False):
    intent = dex.prepare(side, quote, wallet)
    if type(nonce) is not int or not 0 <= nonce < 2**64 - 2:
        raise RpcError("invalid native nonce")
    if any(type(value) is not int or value < 0 for value in (balances.native, balances.stable, balances.allowance)):
        raise RpcError("invalid balances or allowance")
    cap = atomic(dex.settings.allowance_cap, STABLE_SCALE)
    if side == "BUY":
        if intent.limit > min(cap, balances.stable) or balances.allowance > cap:
            raise RpcError("USDT balance or bounded allowance policy prevents buy")
        if balances.allowance < intent.limit:
            raise RpcError("insufficient m.USDT allowance for NetSwap buy")
    fee = estimate(intent, wallet, nonce, quote)
    if direct:
        if (not isinstance(fee, Fee) or fee.intent_hash != intent_hash(intent, wallet, nonce)
                or fee.block_hash != quote.block_hash or type(fee.gas) is not int or fee.gas < 21000
                or type(fee.gas_price) is not int or fee.gas_price <= 0):
            raise RpcError("invalid transaction gas fields")
        maximum = fee.gas * fee.gas_price
        if maximum > native_units(dex.settings.fee_cap):
            raise RpcError("transaction gas exceeds cap")
    else:
        require_bounded_fee(fee, intent, wallet, nonce, quote, native_units(dex.settings.fee_cap))
        maximum = fee.maximum
    if balances.native < intent.value + native_units(dex.settings.reserve) + maximum:
        raise RpcError("insufficient METIS after principal, fee bounds and reserve")
    return ((intent, fee),), maximum


def plan_trade(dex, side, quote, wallet, balances, market, estimate, nonce, *, prior_fees=0):
    if quote.stable_token != M_USDT:
        raise RpcError("secondary route requires the integrated settlement coordinator")
    steps, maximum = bounded_steps(dex, side, quote, wallet, balances, estimate, nonce)
    intent = steps[-1][0]
    if (not isinstance(market, MarketQuote) or market.base_units != quote.amount
            or not isfinite(market.expires) or dex.clock() >= min(quote.expires, market.expires)):
        raise RpcError("fresh full-volume opposing market quote unavailable")
    amounts = (market.buy_total, market.sell_total, market.buy_fee, market.sell_fee)
    if (any(not isinstance(value, Decimal) or not value.is_finite() or value < 0 for value in amounts)
            or min(market.buy_total, market.sell_total) <= 0 or market.sell_fee >= market.sell_total):
        raise RpcError("invalid opposing market totals or fees")
    stable_limit = Decimal(intent.limit) / STABLE_SCALE
    network = Decimal(quote.stable_fee(maximum + prior_fees)) / STABLE_SCALE
    profit = (market.sell_total - market.sell_fee - stable_limit if side == "BUY"
              else stable_limit - market.buy_total - market.buy_fee) - network
    dex.require_current(quote, intent)
    if dex.logger:
        dex.logger.debug("%s execution gas and L1 bounds %s; network m.USDT=%s; profit=%s",
                         side, [(fee.gas * fee.gas_price, fee.l1_estimate, fee.l1_maximum)
                                for _, fee in steps], network, profit)
    return Plan(steps, maximum, profit, min(quote.expires, market.expires))


def sign_intent(intent, fee, wallet, nonce, load_key):
    """Sign the exact preflighted legacy EIP-155 transaction."""
    if intent.operation not in {"BUY", "SELL"} or intent.target != ROUTER:
        raise RpcError("only NetSwap swaps may be signed")
    if fee.intent_hash != intent_hash(intent, wallet, nonce):
        raise RpcError("transaction differs from fee-checked intent")
    try:
        account = Account.from_key(load_key())
        if address(account.address) != wallet:
            raise ValueError
        router = contract("router", ROUTER)
        fn, arguments = router.decode_function_input(intent.data)
        transaction = fn(**arguments).build_transaction({
            "chainId": CHAIN_ID, "nonce": nonce,
            "value": intent.value, "gas": fee.gas, "gasPrice": fee.gas_price,
        })
        if bytes.fromhex(transaction["data"][2:]) != intent.data:
            raise ValueError("signed calldata differs from plan")
        signed = account.sign_transaction(transaction)
    except Exception:
        raise RpcError("local METIS key loading, matching or signing failed") from None
    return "0x" + signed.hash.hex(), bytes(signed.raw_transaction)


@dataclass(frozen=True)
class Receipt:
    hash: str
    nonce: int
    sender: str
    target: str
    status: Status
    canonical: bool
    fee: int
    chain_id: int = CHAIN_ID


class Journal:
    """Archive intent and signed hash before the transport is called."""

    def __init__(self, path):
        self.path = path
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS netswap (
                hash TEXT PRIMARY KEY, wallet TEXT NOT NULL, nonce TEXT NOT NULL,
                intent TEXT NOT NULL, state TEXT NOT NULL, UNIQUE(wallet, nonce))""")
            db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS netswap_unresolved
                ON netswap(wallet) WHERE state = 'UNKNOWN'""")

    @staticmethod
    def claim(db, table, tx_hash, wallet, nonce, payload, *, retry=False):
        """Shared nonce namespace for integrated and standalone writers on chain 1088."""
        wallet = address(wallet)
        if type(nonce) is not int or not 0 <= nonce < 2**64 - 2:
            raise RpcError("invalid METIS nonce")
        last = db.execute(f"SELECT nonce, state FROM {table} WHERE lower(wallet)=?", (wallet,)).fetchall()
        if any(state not in ('SUCCESS', 'FAILED') and not (
                retry and state == 'RETRY_PENDING' and int(number) + 1 == nonce) for number, state in last):
            raise RpcError("METIS transaction or nonce already used or unresolved")
        if last and nonce != max(int(number) for number, _ in last) + 1:
            raise RpcError("METIS nonce already used or next nonce is ambiguous")
        db.execute(f"INSERT INTO {table} VALUES (?, ?, ?, ?, 'UNKNOWN')",
                   (tx_hash, wallet, str(nonce), json.dumps(payload)))

    def begin(self, tx_hash, wallet, nonce, intent, fee):
        payload = asdict(intent) | {"data": intent.data.hex(), "max_fee": fee.maximum,
                                    "chain": CHAIN_ID, "intent_hash": intent_hash(intent, address(wallet), nonce),
                                    "signed_hash": tx_hash}
        try:
            with closing(sqlite3.connect(self.path)) as db, db:
                db.execute("BEGIN IMMEDIATE")
                self.claim(db, "netswap", tx_hash, wallet, nonce, payload)
        except sqlite3.IntegrityError:
            raise RpcError("METIS transaction or nonce already used or unresolved") from None

    def pending(self, wallet):
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT hash, nonce, intent FROM netswap WHERE lower(wallet) = ? AND state = 'UNKNOWN'",
                             (address(wallet),)).fetchone()
        if not row:
            return None
        payload = json.loads(row[2])
        if payload.get("integrated_trade"):
            raise RpcError("integrated METIS intent requires cross-venue reconciliation")
        return row[0], int(row[1]), payload

    def settle(self, wallet, tx_hash, status):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""UPDATE netswap SET state=? WHERE lower(wallet)=? AND hash=? AND state='UNKNOWN'
                       AND json_extract(intent,'$.integrated_trade') IS NULL""",
                       (status, address(wallet), tx_hash))


class ReservationPort(Protocol):
    def available(self, side: str, amount: int) -> bool: ...
    def reserve(self, transaction_hash: str, side: str, amount: int) -> bool: ...
    def release(self, transaction_hash: str) -> None: ...


class Execution:
    """Offline-tested lifecycle with injected market, fee, reservation and EVM ports."""

    def __init__(self, dex, wallet, journal, port, market, reservations, *, load_key=None, authorize=None, trades=None):
        self.dex, self.wallet, self.journal = dex, address(wallet), journal
        self.port, self.market, self.reservations = port, market, reservations
        self.trades = trades
        self._authorize = authorize
        self._key = load_key or (lambda: os.environ["METIS_PRIVATE_KEY"])
        self._lock = Lock()

    def pending(self):
        return self.journal.pending(self.wallet)

    def reconcile(self):
        pending = self.pending()
        if pending is None:
            return None
        tx_hash, nonce, intent = pending
        try:
            result = self.port.receipt(tx_hash, self.dex.settings.receipt_timeout)
        except (TimeoutError, RpcError, OSError):
            result = None
        if (not isinstance(result, Receipt) or result.hash != tx_hash or result.sender != self.wallet
                or result.target != intent["target"] or type(result.nonce) is not int or result.nonce != nonce
                or result.chain_id != CHAIN_ID or result.canonical is not True
                or result.status not in (Status.SUCCESS, Status.FAILED)
                or type(result.fee) is not int or not 0 <= result.fee <= intent["max_fee"]):
            if self.dex.logger:
                self.dex.logger.info("METIS %s UNKNOWN", tx_hash)
            return Status.UNKNOWN
        # Release must be idempotent. Persisting terminal state follows release
        # so a crash can retry the release while the journal still blocks sends.
        self.reservations.release(tx_hash)
        self.journal.settle(self.wallet, tx_hash, result.status)
        if self.trades:
            self.trades.info("METIS %s %s fee_wei=%d", tx_hash, result.status, result.fee)
        self.dex.balances(self.wallet)
        return result

    def attempt(self, side):
        with self._lock:
            if self.pending():
                return self.reconcile()
            return self._attempt(side)

    def _require_authorized(self):
        if self._authorize is None or self._authorize() is not True:
            raise RpcError("METIS execution is disabled")

    def _attempt(self, side):
        self._require_authorized()
        quote = self.dex.quote()
        if self.market is None or self.reservations is None or not self.reservations.available(side, quote.amount):
            raise RpcError("shared market or reservation data unavailable")
        balance = self.dex.balances(self.wallet, quote.block)
        nonce_evidence = verified_nonce(self.port, self.wallet, quote)
        nonce = nonce_evidence.confirmed
        plan = plan_trade(self.dex, side, quote, self.wallet, balance, self.market(quote.amount),
                          self.port.estimate, nonce)
        if plan.profit <= self.dex.settings.profit_threshold:
            raise RpcError("profit is not strictly above the Worker threshold")
        intent, fee = plan.steps[0]
        self.dex.require_current(quote, intent)
        self._require_authorized()
        tx_hash, packet = sign_intent(intent, fee, self.wallet, nonce, self._key)
        self.dex.require_current(quote, intent)
        if (self.dex.clock() >= plan.expires
                or verified_nonce(self.port, self.wallet, quote) != nonce_evidence):
            raise RpcError("market opportunity expired before submission")
        self._require_authorized()
        if not self.reservations.reserve(tx_hash, side, quote.amount):
            raise RpcError("shared balance reservation rejected")
        try:
            self.journal.begin(tx_hash, self.wallet, nonce, intent, fee)
        except Exception:
            # A concurrent attempt with the same hash can own the reservation.
            pending = self.pending()
            if pending is None or pending[0] != tx_hash:
                self.reservations.release(tx_hash)
            raise
        if verified_nonce(self.port, self.wallet, quote) != nonce_evidence:
            raise RpcError("METIS nonce changed after durable intent")
        self._require_authorized()
        if self.dex.logger:
            self.dex.logger.info("METIS %s transaction %s", intent.operation, tx_hash)
        try:
            self.port.submit(packet)
        except Exception:
            if self.dex.logger:
                self.dex.logger.warning("METIS %s submission uncertain", tx_hash)
        return self.reconcile()
