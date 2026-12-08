"""Cross-venue records in the existing KuCoin journal and host-local ownership."""

from contextlib import closing, contextmanager
from dataclasses import asdict
import fcntl
import json
import os
from pathlib import Path
import sqlite3
import stat

from balance_manager import Resource


@contextmanager
def execution_ownership():
    """Fence all cooperating execution processes on this host and mount namespace."""
    path = "/tmp/bot-arbitrage-execution.lock"
    pid = os.getpid()
    active = True
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                or info.st_nlink != 1 or info.st_mode & 0o077):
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

        yield held
    finally:
        active = False
        os.close(fd)


class ExecutionJournal:
    LEGACY = {"saucerswap": "transactions", "netswap": "netswap", "kucoin": "kucoin_orders"}
    TERMINAL = ("COMPLETE", "FIRST_FAILED", "ABORTED")
    REQUIRED = {
        "saucerswap": {"id", "worker", "status", "fingerprint", "operation", "max_fee", "hbar_units", "usdc_limit"},
        "netswap": {"hash", "wallet", "nonce", "intent", "state"},
        "kucoin": {"client_oid", "intent", "state", "order_id", "outcome"},
    }

    def __init__(self, paths):
        if set(paths) != set(self.LEGACY):
            raise ValueError("all existing venue journal paths are required")
        self.paths = {name: Path(path).resolve(strict=True) for name, path in paths.items()}
        self.path = self.paths["kucoin"]
        self.inspect()
        with self._connect(self.path) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS arb_trades (
                    id TEXT PRIMARY KEY, worker TEXT NOT NULL, side TEXT NOT NULL,
                    policy TEXT NOT NULL, resources TEXT NOT NULL, state TEXT NOT NULL,
                    realized TEXT
                );
                CREATE UNIQUE INDEX IF NOT EXISTS arb_open_worker
                    ON arb_trades(worker) WHERE state NOT IN ('COMPLETE','FIRST_FAILED','ABORTED');
                CREATE TABLE IF NOT EXISTS arb_actions (
                    trade TEXT NOT NULL REFERENCES arb_trades(id), seq INTEGER NOT NULL,
                    venue TEXT NOT NULL, identity TEXT NOT NULL, operation TEXT NOT NULL,
                    intent TEXT NOT NULL, actual TEXT,
                    PRIMARY KEY(trade,seq), UNIQUE(venue,identity)
                );
            """)

    @staticmethod
    @contextmanager
    def _connect(path):
        with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db, db:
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
                rows = db.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone()
                # Prior schemas cannot prove cross-venue disposition or actual fees.
                status[name] = "legacy_unlinked" if rows else "complete_resolved"
        return status

    def start(self, identity, worker, side, policy, resources):
        with self._connect(self.path) as db:
            db.execute("INSERT INTO arb_trades VALUES (?,?,?,?,?,'ACTIVE',NULL)", (
                identity, worker, side, json.dumps(policy),
                json.dumps([asdict(resource) for resource in resources]),
            ))

    def trade(self, worker):
        with self._connect(self.path) as db:
            return db.execute("SELECT * FROM arb_trades WHERE worker=? AND state NOT IN (?,?,?)",
                              (worker, *self.TERMINAL)).fetchone()

    def open(self):
        with self._connect(self.path) as db:
            return db.execute("SELECT * FROM arb_trades WHERE state NOT IN (?,?,?)",
                              self.TERMINAL).fetchall()

    def actions(self, trade):
        with self._connect(self.path) as db:
            return db.execute("SELECT * FROM arb_actions WHERE trade=? ORDER BY seq", (trade,)).fetchall()

    def intent(self, trade, seq, venue, identity, operation, proof):
        with self._connect(self.path) as db:
            db.execute("INSERT INTO arb_actions VALUES (?,?,?,?,?,?,NULL)",
                       (trade, seq, venue, identity, operation, json.dumps(proof)))

    def actual(self, trade, seq, actual):
        with self._connect(self.path) as db:
            row = db.execute("UPDATE arb_actions SET actual=? WHERE trade=? AND seq=? AND actual IS NULL",
                             (json.dumps(actual), trade, seq))
            if row.rowcount != 1:
                raise RuntimeError("action already settled or missing")

    def finish(self, trade, state, realized=None):
        with self._connect(self.path) as db:
            db.execute("UPDATE arb_trades SET state=?, realized=? WHERE id=?",
                       (state, None if realized is None else str(realized), trade))

    def uncertain_resources(self, exclude):
        with self._connect(self.path) as db:
            rows = db.execute("""
                SELECT resources FROM arb_trades WHERE id != ? AND (
                    state = 'INCOMPLETE' OR (state = 'ACTIVE' AND EXISTS (
                        SELECT 1 FROM arb_actions WHERE trade = arb_trades.id AND actual IS NULL
                    ))
                )
            """, (exclude,)).fetchall()
        return {Resource(**key) for row in rows for key in json.loads(row[0])}
