"""Cross-venue records in the existing KuCoin journal and host-local ownership."""

from contextlib import closing, contextmanager
from dataclasses import asdict
import fcntl
import json
import os
import re
from pathlib import Path
import sqlite3
import stat

from balance_manager import Resource
from dex.netswap.config import CHAIN_ID
from dex.netswap.execution import Journal as MetisJournal, intent_hash
from dex.netswap.client import Intent


EXECUTION_LOCK = Path("/run/bot-arbitrage/execution.lock")
LOCK_OWNER = 0


@contextmanager
def execution_ownership():
    """Fence all cooperating execution processes on this host and mount namespace."""
    path = EXECUTION_LOCK
    parent = path.parent.stat(follow_symlinks=False)
    if not stat.S_ISDIR(parent.st_mode) or parent.st_uid != LOCK_OWNER or parent.st_mode & 0o022:
        raise RuntimeError("execution lock directory is unsafe")
    pid = os.getpid()
    active = True
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != LOCK_OWNER
                or info.st_nlink != 1 or stat.S_IMODE(info.st_mode) != 0o640):
            raise RuntimeError("execution ownership file is unsafe")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

        def held():
            if not active or os.getpid() != pid:
                return False
            try:
                current = os.stat(path, follow_symlinks=False)
                opened = os.fstat(fd)
                return (opened.st_dev, opened.st_ino) == (current.st_dev, current.st_ino)
            except OSError:
                return False

        if not held():
            raise RuntimeError("execution lock identity changed")
        yield held
    finally:
        active = False
        os.close(fd)


class ExecutionJournal:
    LEGACY = {"saucerswap": "transactions", "netswap": "netswap", "kucoin": "kucoin_orders"}
    TERMINAL = ("COMPLETE", "FIRST_FAILED", "ABORTED", "FAILED", "INCOMPLETE_FINAL")
    REQUIRED = {
        "saucerswap": {"id", "worker", "status", "fingerprint", "operation", "max_fee", "hbar_units", "usdc_limit"},
        "netswap": {"hash", "wallet", "nonce", "intent", "state"},
        "kucoin": {"client_oid", "intent", "state", "order_id", "outcome"},
    }

    def __init__(self, paths, *, read_only=False):
        self.read_only = read_only
        if set(paths) != set(self.LEGACY):
            raise ValueError("all existing venue journal paths are required")
        self.paths = {name: Path(path).resolve(strict=True) for name, path in paths.items()}
        self.path = self.paths["kucoin"]
        if self.read_only:
            return
        self.inspect()
        with self._connect(self.path) as db:
            db.executescript("""
                BEGIN IMMEDIATE;
                CREATE TABLE IF NOT EXISTS arb_trades (
                    id TEXT PRIMARY KEY, worker TEXT NOT NULL, side TEXT NOT NULL,
                    policy TEXT NOT NULL, resources TEXT NOT NULL, state TEXT NOT NULL,
                    realized TEXT
                );
                DROP INDEX IF EXISTS arb_open_worker;
                CREATE UNIQUE INDEX arb_open_worker
                    ON arb_trades(worker) WHERE state NOT IN ('COMPLETE','FIRST_FAILED','ABORTED','FAILED','INCOMPLETE_FINAL');
                CREATE TABLE IF NOT EXISTS arb_actions (
                    trade TEXT NOT NULL REFERENCES arb_trades(id), seq INTEGER NOT NULL,
                    venue TEXT NOT NULL, identity TEXT NOT NULL, operation TEXT NOT NULL,
                    intent TEXT NOT NULL, actual TEXT,
                    PRIMARY KEY(trade,seq), UNIQUE(venue,identity)
                );
            """)

            for table, columns in (
                ("arb_trades", ("baseline", "floors", "disposition")),
                ("arb_actions", ("observation",)),
            ):
                existing = {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}
                for column in columns:
                    if column not in existing:
                        db.execute(f"ALTER TABLE {table} ADD COLUMN {column} TEXT")

    @contextmanager
    def _connect(self, path):
        mode = "ro" if self.read_only else "rw"
        with closing(sqlite3.connect(path.as_uri() + "?mode=" + mode, uri=True)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA synchronous=FULL")
            yield db

    def inspect(self):
        """An empty, intact table still requires separate authoritative account evidence."""
        status = {}
        for name, table in self.LEGACY.items():
            with self._connect(self.paths[name]) as db:
                if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                    raise RuntimeError("invalid venue journal")
                columns = {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}
                if not self.REQUIRED[name] <= columns:
                    status[name] = "incomplete_schema"
                    continue
                if name == "netswap":
                    status[name] = self._inspect_metis()
                    continue
                rows = db.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone()
                # Prior schemas cannot prove cross-venue disposition or actual fees.
                status[name] = "legacy_unlinked" if rows else "complete_resolved"
        return status

    def _inspect_metis(self):
        # Match the writer's database order and keep a single rollback-journal
        # snapshot across both the nonce claim and its linked action.
        with self._connect(self.path) as db:
            table = "main.netswap"
            if self.path != self.paths["netswap"]:
                db.execute("ATTACH DATABASE ? AS metis", (self.paths["netswap"].as_uri() + "?mode=ro",))
                table = "metis.netswap"
            db.execute("BEGIN")
            exists = db.execute("SELECT 1 FROM main.sqlite_master WHERE type='table' AND name='arb_actions'").fetchone()
            rows = db.execute(f"SELECT hash, wallet, nonce, intent, state FROM {table}").fetchall()
            if not exists:
                return "legacy_unlinked" if rows else "complete_resolved"
            linked_count = db.execute("SELECT count(*) FROM main.arb_actions WHERE venue='NetSwap'").fetchone()[0]
            if linked_count > len(rows):
                return "inconsistent_nonce_link"
            for row in rows:
                identity, wallet, nonce, payload, state = row
                proof = json.loads(payload)
                trade = proof.pop("integrated_trade", None)
                if not trade:
                    return "legacy_unlinked"
                self._validate_nonce(identity, proof)
                linked = db.execute("""SELECT intent, actual FROM main.arb_actions
                        WHERE trade=? AND venue='NetSwap' AND identity=?""", (trade, identity)).fetchone()
                if (not linked or json.loads(linked["intent"]) != proof or wallet != proof["wallet"]
                        or nonce != str(proof["nonce"])):
                    return "inconsistent_nonce_link"
                actual = json.loads(linked["actual"]) if linked["actual"] else None
                expected = ("SUCCESS" if actual["status"] == "success" else "FAILED") if actual else "UNKNOWN"
                if state != expected:
                    return "inconsistent_nonce_link"
            return "complete_resolved"

    def _metis_table(self, db):
        path = self.paths["netswap"]
        if path == self.path:
            return "netswap"
        db.execute("ATTACH DATABASE ? AS metis", (path.as_uri() + "?mode=rw",))
        # SQLite's attached-file commit needs on-disk rollback journals and FULL sync.
        for schema in ("main", "metis"):
            if db.execute(f"PRAGMA {schema}.journal_mode").fetchone()[0] != "delete":
                raise RuntimeError("atomic Metis intent linkage requires rollback journaling")
        db.execute("PRAGMA metis.synchronous=FULL")
        return "metis.netswap"

    @staticmethod
    def _validate_nonce(identity, proof):
        wallet, nonce = proof["wallet"], proof["nonce"]
        signed_intent = proof["intent"]
        draft = Intent(**(signed_intent | {"data": bytes.fromhex(signed_intent["data"])}))
        if (proof["chain"] != CHAIN_ID or proof["signed_hash"] != identity
                or not re.fullmatch(r"0x[0-9a-f]{64}", identity)
                or not re.fullmatch(r"0x[0-9a-f]{64}", proof["nonce_block"])
                or draft.target != proof.get("target", draft.target)
                or intent_hash(draft, wallet, nonce) != proof["intent_hash"]):
            raise ValueError("signed Metis nonce provenance is incomplete")

    def settlement_history_complete(self):
        with self._connect(self.path) as db:
            return db.execute("""SELECT 1 FROM arb_trades WHERE state IN ('COMPLETE','FIRST_FAILED','ABORTED','FAILED','INCOMPLETE_FINAL')
                                 AND disposition IS NULL LIMIT 1""").fetchone() is None

    def start(self, identity, worker, side, policy, resources, baseline, floors):
        with self._connect(self.path) as db:
            db.execute("""INSERT INTO arb_trades (id, worker, side, policy, resources, state, baseline, floors)
                        VALUES (?,?,?,?,?,'ACTIVE',?,?)""", (
                identity, worker, side, json.dumps(policy),
                json.dumps([asdict(resource) for resource in resources]), json.dumps(baseline),
                json.dumps([[asdict(key), str(amount)] for key, amount in floors.items()]),
            ))

    def trade(self, worker):
        with self._connect(self.path) as db:
            return db.execute("SELECT * FROM arb_trades WHERE worker=? AND state NOT IN (?,?,?,?,?)",
                              (worker, *self.TERMINAL)).fetchone()

    def open(self):
        with self._connect(self.path) as db:
            return db.execute("SELECT * FROM arb_trades WHERE state NOT IN (?,?,?,?,?)",
                              self.TERMINAL).fetchall()

    def actions(self, trade):
        with self._connect(self.path) as db:
            return db.execute("SELECT * FROM arb_actions WHERE trade=? ORDER BY seq", (trade,)).fetchall()

    def intent(self, trade, seq, venue, identity, operation, proof, observation):
        with self._connect(self.path) as db:
            if venue == "NetSwap":
                self._validate_nonce(identity, proof)
                table = self._metis_table(db)
                db.execute("BEGIN IMMEDIATE")
                MetisJournal.claim(db, table, identity, proof["wallet"], proof["nonce"],
                                   proof | {"integrated_trade": trade})
            db.execute("""INSERT INTO arb_actions (trade,seq,venue,identity,operation,intent,observation)
                        VALUES (?,?,?,?,?,?,?)""",
                       (trade, seq, venue, identity, operation, json.dumps(proof), json.dumps(observation)))

    def actual(self, trade, seq, actual):
        with self._connect(self.path) as db:
            action = db.execute("SELECT venue, identity FROM arb_actions WHERE trade=? AND seq=?",
                                (trade, seq)).fetchone()
            if action and action["venue"] == "NetSwap":
                table = self._metis_table(db)
                db.execute("BEGIN IMMEDIATE")
                status = "SUCCESS" if actual["status"] == "success" else "FAILED"
                changed = db.execute(f"UPDATE {table} SET state=? WHERE hash=? AND state='UNKNOWN'",
                                     (status, action["identity"]))
                if changed.rowcount != 1:
                    raise RuntimeError("Metis nonce claim missing or already terminal")
            row = db.execute("UPDATE arb_actions SET actual=? WHERE trade=? AND seq=? AND actual IS NULL",
                             (json.dumps(actual), trade, seq))
            if row.rowcount != 1:
                raise RuntimeError("action already settled or missing")

    def finish(self, trade, state, realized=None, disposition=None):
        with self._connect(self.path) as db:
            db.execute("BEGIN IMMEDIATE")
            if state in {"COMPLETE", "FIRST_FAILED", "FAILED", "INCOMPLETE_FINAL"} and (
                not disposition or db.execute("SELECT 1 FROM arb_actions WHERE trade=? AND actual IS NULL",
                                              (trade,)).fetchone()
            ):
                raise ValueError("attributed settlement required")
            if state == "ABORTED":
                if db.execute("SELECT 1 FROM arb_actions WHERE trade=?", (trade,)).fetchone():
                    raise ValueError("cannot abort after a durable send intent")
                disposition = {"no_send": True}
            updated = db.execute("""UPDATE arb_trades SET state=?, realized=?, disposition=?
                                  WHERE id=? AND state='ACTIVE'""",
                       (state, None if realized is None else str(realized),
                        json.dumps(disposition) if disposition is not None else None, trade))
            if updated.rowcount != 1:
                raise RuntimeError("trade already terminal or missing")

    def uncertain_resources(self, exclude):
        with self._connect(self.path) as db:
            rows = db.execute("""
                SELECT resources FROM arb_trades WHERE id != ? AND (
                    state = 'INCOMPLETE' OR (state = 'ACTIVE' AND EXISTS (
                        SELECT 1 FROM arb_actions WHERE trade = arb_trades.id
                    ))
                )
            """, (exclude,)).fetchall()
        return {Resource(**key) for row in rows for key in json.loads(row[0])}
