"""QS01: fixed-pair execution with explicit admission, signing and write ports.

No service or default signing/writing transport is constructed here. The future
shared coordinator must own cross-venue reservations and the production fence.
"""
from contextlib import closing
from dataclasses import dataclass
import json
from math import isfinite
import os
from pathlib import Path
import re
import sqlite3
import stat
from threading import Lock
from time import monotonic, sleep, time
from types import MappingProxyType

from eth_account import Account
from eth_account.typed_transactions import TypedTransaction
from eth_abi import decode
from hexbytes import HexBytes
from web3 import Web3

from config import address
from network_read import read_budget
from rpc import RpcError, quantity
from .client import Quote, SWAP, calldata
from .config import CHAIN_ID, DEADLINE, PAIR, ROUTER, SLIPPAGE_BPS, VALIDITY
from .receipt import Settlement, finalized


@dataclass(frozen=True)
class Settings:
    # Explicit atomic POL limits, never copied from the METIS policy.
    fee_cap: int
    reserve: int
    retry: int = 5
    max_attempts: int = 2
    receipt_timeout: int = 30
    deadline: int = DEADLINE
    quote_validity: int = VALIDITY
    slippage_bps: int = SLIPPAGE_BPS
    gas_multiplier: int = 2
    balance_interval: int = 1800
    liquidity_interval: int = 300
    cycle_interval: int = 5

    def __post_init__(self):
        if (type(self.fee_cap) is not int or not 0 < self.fee_cap < 2**256
                or type(self.reserve) is not int or not 0 <= self.reserve < 2**256
                or type(self.slippage_bps) is not int or not 0 <= self.slippage_bps < 10000
                or type(self.gas_multiplier) is not int or not 1 <= self.gas_multiplier <= 10
                or type(self.max_attempts) is not int or self.max_attempts not in (1, 2)
                or type(self.quote_validity) is not int or not 1 <= self.quote_validity <= 60
                or any(type(n) is not int or not 1 <= n <= 86400 for n in
                       (self.retry, self.receipt_timeout, self.deadline, self.balance_interval,
                        self.liquidity_interval, self.cycle_interval))):
            raise ValueError("invalid QuickSwap execution settings")


@dataclass(frozen=True)
class Balances:
    block: int
    anchor: str
    timestamp: int
    expires: int
    native: int
    base: int
    stable: int
    base_allowance: int
    stable_allowance: int


def balances(dex, wallet, quote=None):
    """Same-block native/token balances and separate router allowances."""
    wallet = address(wallet)
    if dex.pair != PAIR:
        raise RpcError("unexpected QuickSwap execution pair")
    q = dex.quote() if quote is None else quote
    if not isinstance(q, Quote) or q.amount != PAIR.amount:
        raise RpcError("invalid balance observation quote")
    if quantity(dex.rpc("eth_chainId")) != CHAIN_ID:
        raise RpcError("wrong chain")
    tag = hex(q.block)
    dex._check(q)
    native = quantity(dex.rpc("eth_getBalance", wallet, tag))
    if native >= 2**256:
        raise RpcError("invalid POL balance")
    base, stable, base_allowance, stable_allowance = dex._calls(tag, (
        (PAIR.base, "balanceOf", wallet), (PAIR.quote, "balanceOf", wallet),
        (PAIR.base, "allowance", wallet, ROUTER), (PAIR.quote, "allowance", wallet, ROUTER),
    ))
    dex._check(q)
    return Balances(q.block, q.anchor, q.timestamp, q.expires, native, base, stable, base_allowance, stable_allowance)


@dataclass(frozen=True)
class Prepared:
    side: str
    quote: Quote
    transaction: MappingProxyType
    maximum_fee: int
    prior_fee: int
    balances: Balances


@dataclass(frozen=True)
class Attempt:
    trade_id: str
    side: str
    number: int
    tx_hash: str
    wallet: str
    transaction: MappingProxyType
    anchor: str
    state: str
    settled: float | None
    base: int = 0
    stable: int = 0
    fee: int = 0


class Journal:
    """Durable Polygon wallet/nonce and trade/attempt claims.

    The service must supply one stable local path per execution namespace,
    with an owner-controlled parent. QS03 will integrate cross-venue journals.
    """
    def __init__(self, path, *, initialize=False):
        self.path = Path(path)
        parent = self.path.parent.stat()
        if parent.st_uid != os.geteuid() or parent.st_mode & 0o022:
            raise RpcError("QuickSwap journal parent is not owner controlled")
        # Only a separate, explicit bootstrap may create a new database.
        # Startup/restart never silently recreates lost execution history.
        if initialize:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
            os.close(fd)
            self._initialize()
        with closing(self._connect()) as db:
            if db.execute("PRAGMA user_version").fetchone() != (1,):
                raise RpcError("QuickSwap journal version missing or unsupported")
            columns = tuple(row[1] for row in db.execute("PRAGMA table_info(quickswap_attempt)"))
            indexes = {row[1]: (row[2], row[4]) for row in db.execute("PRAGMA index_list(quickswap_attempt)")}
            if (columns != ("wallet", "trade_id", "side", "number", "hash", "nonce", "tx", "anchor",
                            "state", "settled", "base", "stable", "fee")
                    or indexes.get("quickswap_pending") != (1, 1)
                    or sum(unique and not partial for unique, partial in indexes.values()) != 3):
                raise RpcError("QuickSwap journal schema or nonce constraints missing")

    def _initialize(self):
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE quickswap_attempt (
                wallet TEXT NOT NULL, trade_id TEXT NOT NULL, side TEXT NOT NULL,
                number INTEGER NOT NULL, hash TEXT NOT NULL UNIQUE,
                nonce TEXT NOT NULL, tx TEXT NOT NULL, anchor TEXT NOT NULL,
                state TEXT NOT NULL CHECK(state IN ('UNKNOWN','SUCCESS','FAILED')),
                settled REAL, base TEXT NOT NULL DEFAULT '0', stable TEXT NOT NULL DEFAULT '0',
                fee TEXT NOT NULL DEFAULT '0',
                PRIMARY KEY(wallet,trade_id,number), UNIQUE(wallet,nonce))""")
            db.execute("""CREATE UNIQUE INDEX quickswap_pending
                ON quickswap_attempt(wallet) WHERE state='UNKNOWN'""")
            db.execute("PRAGMA user_version=1")

    def _connect(self):
        try:
            st = self.path.lstat()
        except FileNotFoundError:
            raise RpcError("QuickSwap journal missing; recovery required") from None
        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.geteuid() or st.st_mode & 0o077:
            raise RpcError("QuickSwap journal is not a private regular file")
        # mode=rw prevents silent recreation of a missing journal.
        db = sqlite3.connect(self.path.resolve().as_uri() + "?mode=rw", uri=True, timeout=1)
        db.execute("PRAGMA synchronous=FULL")
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='quickswap_integrated'").fetchone():
            db.close()
            raise RpcError("QuickSwap integrated journal requires the shared coordinator")
        return db

    @staticmethod
    def _row(row):
        if row is None:
            return None
        wallet, trade, side, number, tx_hash, _, tx, anchor, state, stamp, base, stable, fee = row
        return Attempt(trade, side, number, tx_hash, wallet, MappingProxyType(json.loads(tx)), anchor,
                       state, stamp, int(base), int(stable), int(fee))

    def pending(self, wallet):
        with closing(self._connect()) as db:
            return self._row(db.execute("SELECT * FROM quickswap_attempt WHERE wallet=? AND state='UNKNOWN'",
                                        (address(wallet),)).fetchone())

    def latest(self, wallet, trade_id):
        with closing(self._connect()) as db:
            return self._row(db.execute("""SELECT * FROM quickswap_attempt WHERE wallet=? AND trade_id=?
                ORDER BY number DESC LIMIT 1""", (address(wallet), trade_id)).fetchone())

    def by_hash(self, wallet, tx_hash):
        with closing(self._connect()) as db:
            return self._row(db.execute("SELECT * FROM quickswap_attempt WHERE wallet=? AND hash=?",
                                        (address(wallet), tx_hash)).fetchone())

    @staticmethod
    def eligible(previous, side, now, settings):
        if type(now) not in (int, float) or not isfinite(now):
            raise RpcError("invalid QuickSwap retry time")
        if previous is None:
            return 1
        if (previous.side != side or previous.state != "FAILED" or previous.number >= settings.max_attempts
                or previous.settled is None or now < previous.settled + settings.retry):
            raise RpcError("QuickSwap attempt not eligible for retry")
        return previous.number + 1

    def claim(self, wallet, trade_id, plan, tx_hash, now, settings):
        wallet = address(wallet)
        if not isinstance(trade_id, str) or not re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", trade_id):
            raise ValueError("invalid trade identity")
        if not isinstance(plan, Prepared) or not re.fullmatch(r"0x[0-9a-f]{64}", tx_hash):
            raise RpcError("invalid QuickSwap journal claim")
        tx = dict(plan.transaction)
        if (tx["chainId"] != CHAIN_ID or tx["to"].lower() != ROUTER
                or type(tx["nonce"]) is not int or not 0 <= tx["nonce"] < 2**64 - 1):
            raise RpcError("invalid QuickSwap journal transaction")
        try:
            with closing(self._connect()) as db, db:
                db.execute("BEGIN IMMEDIATE")
                previous = self._row(db.execute("""SELECT * FROM quickswap_attempt WHERE wallet=? AND trade_id=?
                    ORDER BY number DESC LIMIT 1""", (wallet, trade_id)).fetchone())
                number = self.eligible(previous, plan.side, now, settings)
                if previous is None and plan.prior_fee != 0:
                    raise RpcError("unexpected prior fee for first attempt")
                if (previous is not None and (tx["nonce"] <= previous.transaction["nonce"]
                        or plan.prior_fee != previous.fee)):
                    raise RpcError("QuickSwap retry nonce or prior fee changed")
                used = db.execute("SELECT nonce FROM quickswap_attempt WHERE wallet=?", (wallet,)).fetchall()
                if used and tx["nonce"] <= max(int(row[0]) for row in used):
                    raise RpcError("QuickSwap nonce moved backwards")
                db.execute("""INSERT INTO quickswap_attempt
                    (wallet,trade_id,side,number,hash,nonce,tx,anchor,state)
                    VALUES (?,?,?,?,?,?,?,?,'UNKNOWN')""",
                    (wallet, trade_id, plan.side, number, tx_hash, str(tx["nonce"]),
                     json.dumps(tx, sort_keys=True), plan.quote.anchor))
        except sqlite3.IntegrityError:
            raise RpcError("QuickSwap nonce or trade already claimed") from None

    def settle(self, attempt, result, now):
        status = "SUCCESS" if result.success else "FAILED"
        with closing(self._connect()) as db, db:
            changed = db.execute("""UPDATE quickswap_attempt SET state=?,settled=?,base=?,stable=?,fee=?
                WHERE wallet=? AND hash=? AND state='UNKNOWN'""",
                (status, now, str(result.base_atoms), str(result.quote_atoms), str(result.fee_wei),
                 attempt.wallet, attempt.tx_hash)).rowcount
            if changed != 1:
                # A concurrent reconciler may already have persisted the same
                # evidence. Never let a different terminal result overwrite it.
                current = self._row(db.execute(
                    "SELECT * FROM quickswap_attempt WHERE wallet=? AND hash=?",
                    (attempt.wallet, attempt.tx_hash)).fetchone())
                if (current is None or (current.state, current.base, current.stable, current.fee) !=
                        (status, result.base_atoms, result.quote_atoms, result.fee_wei)):
                    raise RpcError("QuickSwap settlement conflicts or is missing")


class PolygonWriter:
    """Isolate the two allowed write-port RPC calls.

    The caller supplies a time-bounded, *non-retrying* provider and the live
    authorization gate. No endpoint, provider or private key is created here.
    """
    def __init__(self, provider, authorize, wallet):
        self.provider, self.authorize = provider, authorize
        self.wallet = address(wallet)

    def submit(self, packet, *, before_send):
        """Guard the exact fixed-pair signed packet immediately before sending."""
        try:
            if not isinstance(packet, bytes) or not 1 <= len(packet) <= 4096:
                raise ValueError
            tx = TypedTransaction.from_bytes(HexBytes(packet)).as_dict()
            args = decode(SWAP, bytes(tx["data"])[4:])
            amount, limit, path, recipient, deadline = args
            method = "swapTokensForExactTokens" if path == (PAIR.quote, PAIR.base) else "swapExactTokensForTokens"
            if (tx["chainId"] != CHAIN_ID or tx["type"] != 2 or tx["value"] != 0
                    or Web3.to_hex(tx["to"]).lower() != ROUTER or tx["accessList"]
                    or path not in ((PAIR.quote, PAIR.base), (PAIR.base, PAIR.quote))
                    or amount != PAIR.amount or not limit or not deadline or recipient != self.wallet
                    or calldata(method, *args) != Web3.to_hex(tx["data"])
                    or address(Account.recover_transaction(packet)) != self.wallet):
                raise ValueError
        except Exception:
            raise RpcError("QuickSwap writer rejected nonmatching signed swap") from None
        if self.authorize() is not True:
            raise RpcError("QuickSwap writer is disarmed")
        chain = self.provider.make_request("eth_chainId", [])
        if not isinstance(chain, dict) or chain.get("result") != hex(CHAIN_ID) or "error" in chain:
            raise RpcError("QuickSwap writer chain mismatch")
        if self.authorize() is not True or before_send() is not True:
            raise RpcError("QuickSwap writer is disarmed or opportunity expired")
        raw = bytes(packet)
        identity = Web3.to_hex(Web3.keccak(raw))
        result = self.provider.make_request("eth_sendRawTransaction", [Web3.to_hex(raw)])
        if not isinstance(result, dict) or result.get("result") != identity or "error" in result:
            raise RpcError("QuickSwap submission outcome unknown")
        return identity


class Execution:
    """Explicitly injected writer and authorization/admission; read-only by default."""
    def __init__(self, dex, wallet, settings, journal, *, writer=None, load_key=None,
                 authorize=None, admit=None, clock=time, wait=sleep, timer=monotonic):
        self.dex, self.wallet, self.settings, self.journal = dex, address(wallet), settings, journal
        if (dex.pair != PAIR or int(self.wallet, 16) == 0 or not isinstance(settings, Settings)
                or dex.validity != settings.quote_validity):
            raise ValueError("invalid QuickSwap execution context")
        self.writer, self._key, self._authorize, self._admit = writer, load_key, authorize, admit
        self.clock, self.wait, self.timer = clock, wait, timer
        self._lock = Lock()
        self.last_balances = None

    def plan(self, side, *, prior_fee=0):
        """Read-only plan for an exact, fixed-volume swap."""
        self.last_balances = None
        if type(prior_fee) is not int or prior_fee < 0:
            raise ValueError("invalid prior QuickSwap fee")
        q = self.dex.quote()
        snapshot = balances(self.dex, self.wallet, q)
        s = self.settings
        tx = self.dex._prepare(side, self.wallet, q, bps=s.slippage_bps, ttl=s.deadline,
                               gas_multiplier=s.gas_multiplier, fee_cap=s.fee_cap, reserve=s.reserve)
        maximum = tx["gas"] * tx["maxFeePerGas"]
        required = q.buy * (10000 + s.slippage_bps) // 10000 if side == "BUY" else q.amount
        funded = min(snapshot.stable, snapshot.stable_allowance) if side == "BUY" else min(
            snapshot.base, snapshot.base_allowance)
        if snapshot.native < maximum + s.reserve or funded < required:
            raise RpcError("insufficient funds or allowance")
        self.last_balances = snapshot
        return Prepared(side, q, MappingProxyType(tx), maximum, prior_fee, snapshot)

    def _authorized(self):
        if (self._authorize is None or self._authorize() is not True
                or self.writer is None or self._key is None or self._admit is None):
            raise RpcError("QuickSwap execution disabled")

    def _current(self, plan):
        self.dex._check(plan.quote)
        if (quantity(self.dex.rpc("eth_chainId")) != CHAIN_ID
                or quantity(self.dex.rpc("eth_getTransactionCount", self.wallet, "pending"))
                != plan.transaction["nonce"]
                or not plan.quote.timestamp <= self.dex.clock() < min(
                    plan.quote.expires, plan.quote.timestamp + self.settings.deadline)):
            raise RpcError("stale QuickSwap plan or nonce")

    def _sign(self, plan):
        try:
            account = Account.from_key(self._key())
            if address(account.address) != self.wallet:
                raise ValueError
            # Only sign the private, internally generated immutable preflight.
            signed = account.sign_transaction(dict(plan.transaction))
            raw = bytes(signed.raw_transaction)
            digest = Web3.to_hex(Web3.keccak(raw))
            if digest != Web3.to_hex(signed.hash) or address(Account.recover_transaction(raw)) != self.wallet:
                raise ValueError
            return digest, raw
        except Exception:
            raise RpcError("QuickSwap local signing failed") from None

    def reconcile(self):
        """Read-only chain reconciliation remains possible even when disarmed."""
        with self._lock:
            return self._reconcile()

    def _reconcile(self, tx_hash=None):
        # Poll a specific signed attempt after submission, not whatever new
        # trade might now occupy the wallet after another process reconciled.
        pending = (self.journal.pending(self.wallet) if tx_hash is None
                   else self.journal.by_hash(self.wallet, tx_hash))
        if pending is None:
            if tx_hash is not None:
                raise RpcError("QuickSwap signed attempt missing")
            return None
        if pending.state != "UNKNOWN":
            return pending
        try:
            result = finalized(self.dex.rpc, pending.tx_hash, pending.transaction, sender=self.wallet)
        except (RpcError, OSError, TimeoutError, InterruptedError):
            return pending
        if (not isinstance(result, Settlement) or type(result.success) is not bool
                or any(type(n) is not int or n < 0 for n in (result.base_atoms, result.quote_atoms, result.fee_wei))
                or not 0 < result.fee_wei <= pending.transaction["gas"] * pending.transaction["maxFeePerGas"]
                or (result.success and (result.base_atoms != PAIR.amount or not result.quote_atoms))
                or (not result.success and (result.base_atoms or result.quote_atoms))):
            return pending
        self.journal.settle(pending, result, self.clock())
        # Failed refresh cannot undo a verified, durable settlement.
        self.last_balances = None
        try:
            self.last_balances = balances(self.dex, self.wallet)
        except (RpcError, OSError, TimeoutError, InterruptedError, ValueError):
            pass
        return self.journal.by_hash(self.wallet, pending.tx_hash)

    def attempt(self, trade_id, side, *, stop=None):
        """One admitted attempt; at most one retry after a confirmed revert.

        Reinvoke with the same trade ID after the retry delay. A pending result
        is reconciled, never rebroadcast. The coordinator must supply stable
        trade IDs and enforce shared account reservations.
        """
        if not isinstance(trade_id, str) or not re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", trade_id):
            raise ValueError("invalid trade identity")
        if side not in ("BUY", "SELL"):
            raise ValueError("invalid QuickSwap side")
        with self._lock:
            pending = self.journal.pending(self.wallet)
            if pending is not None:
                if pending.trade_id != trade_id or pending.side != side:
                    raise RpcError("unresolved QuickSwap trade blocks new execution")
                return self._reconcile(pending.tx_hash)
            self._authorized()
            previous = self.journal.latest(self.wallet, trade_id)
            self.journal.eligible(previous, side, self.clock(), self.settings)
            plan = self.plan(side, prior_fee=0 if previous is None else previous.fee)
            if self._admit(trade_id, plan) is not True:
                raise RpcError("QuickSwap opportunity not admitted")
            self._current(plan)
            self._authorized()
            if stop is not None and stop.is_set():
                raise RpcError("QuickSwap execution stopped")
            tx_hash, raw = self._sign(plan)
            self._current(plan)
            self._authorized()
            self.journal.claim(self.wallet, trade_id, plan, tx_hash, self.clock(), self.settings)
            # UNKNOWN before the one send. Any crash or ambiguous response after
            # the claim conservatively requires finalized evidence, even if a
            # last-moment gate or transport rejected the send.
            try:
                self._current(plan)
                self._authorized()
                if stop is not None and stop.is_set():
                    raise RpcError("QuickSwap execution stopped")
                def before_send():
                    claimed = self.journal.by_hash(self.wallet, tx_hash)
                    return (claimed is not None and claimed.state == "UNKNOWN"
                            and self._authorize() is True and (stop is None or not stop.is_set())
                            and plan.quote.timestamp <= self.dex.clock() < min(
                                plan.quote.expires, plan.quote.timestamp + self.settings.deadline))

                if self.writer.submit(raw, before_send=before_send) != tx_hash:
                    raise RpcError("QuickSwap submission hash mismatch")
            except Exception:
                pass
            until = self.timer() + self.settings.receipt_timeout
            while self.timer() < until and (stop is None or not stop.is_set()):
                with read_budget(max(0, until - self.timer()), stop):
                    result = self._reconcile(tx_hash)
                if result.state != "UNKNOWN":
                    return result
                remaining = max(0, until - self.timer())
                if stop is not None:
                    stop.wait(min(1, remaining))
                else:
                    self.wait(min(1, remaining))
            return self.journal.by_hash(self.wallet, tx_hash)
