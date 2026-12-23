"""Single-owner authentication and durable, non-financial audit/session state."""
from contextlib import contextmanager
import hashlib
import hmac
import os
from pathlib import Path
import secrets
import sqlite3
import stat
import time

OWNER = "admin"
MAX_ATTEMPTS = 8
WINDOW = 300
N, R, P = 32768, 8, 1
SCHEMA = """
CREATE TABLE owner (id INTEGER PRIMARY KEY CHECK(id=1), salt BLOB NOT NULL, digest BLOB NOT NULL);
CREATE TABLE sessions (token_hash TEXT PRIMARY KEY, created INTEGER NOT NULL, last_seen INTEGER NOT NULL);
CREATE TABLE attempts (at INTEGER NOT NULL);
CREATE INDEX attempts_at ON attempts(at);
CREATE TABLE audit (id INTEGER PRIMARY KEY, at INTEGER NOT NULL, event TEXT NOT NULL, result TEXT NOT NULL);
"""


def derive(password, salt):
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=N, r=R, p=P,
                          dklen=32, maxmem=64 * 1024 * 1024)


def token_hash(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def csrf(token):
    return hmac.new(token.encode("ascii"), b"bot-dashboard-csrf-v1", hashlib.sha256).hexdigest()


def valid_token(token):
    return isinstance(token, str) and len(token) == 43 and all(
        c in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_" for c in token)


def private_path(path, directory=False):
    info = path.lstat()
    correct_kind = stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)
    if not correct_kind or info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise ValueError("Dashboard state requires private owner-only files and directory.")


def provision(state: Path, password: str):
    """First-time local provisioning only; never overwrite existing state."""
    if not 16 <= len(password) <= 256:
        raise ValueError("Use a password of 16 to 256 characters.")
    if not state.is_absolute():
        raise ValueError("Use an absolute dashboard state directory.")
    private_path(state, directory=True)
    salt = secrets.token_bytes(32)
    digest = derive(password, salt)
    path = state / "web-dashboard.sqlite3"
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    os.close(fd)
    try:
        with sqlite3.connect(path) as db:
            db.executescript(SCHEMA)
            db.execute("INSERT INTO owner VALUES(1,?,?)", (salt, digest))
            db.execute("INSERT INTO audit(at,event,result) VALUES(?,?,?)",
                       (int(time.time()), "owner.provision", "success"))
        # Explicit close; sqlite context manager commits but does not close.
        db.close()
    except Exception:
        path.unlink(missing_ok=True)
        raise


class AuthStore:
    def __init__(self, state, idle=1800, absolute=28800, clock=time.time):
        private_path(state, directory=True)
        self.path = state / "web-dashboard.sqlite3"
        private_path(self.path)
        self.clock, self.idle, self.absolute = clock, idle, absolute
        # Fail closed if admin provisioning was not completed; no DB migration here.
        with self.connect() as db:
            row = db.execute("SELECT salt,digest FROM owner WHERE id=1").fetchone()
            if row is None or len(row[0]) != 32 or len(row[1]) != 32:
                raise ValueError("Dashboard owner is not provisioned.")

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def _audit(self, db, event, result, at):
        db.execute("INSERT INTO audit(at,event,result) VALUES(?,?,?)", (at, event, result))

    def login(self, username, password, previous=None):
        now = int(self.clock())
        with self.connect() as db:
            # One owner and shared global limit; concurrent requests cannot bypass it.
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM attempts WHERE at<=?", (now-WINDOW,))
            if db.execute("SELECT COUNT(*) FROM attempts").fetchone()[0] >= MAX_ATTEMPTS:
                return "limited", None
            db.execute("INSERT INTO attempts VALUES(?)", (now,))
            row = db.execute("SELECT salt,digest FROM owner WHERE id=1").fetchone()
            salt, expected = row[0], row[1]
        ok = hmac.compare_digest(derive(password, salt), expected) and username == OWNER
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if not ok:
                self._audit(db, "auth.login", "denied", now)
                return "denied", None
            db.execute("DELETE FROM sessions WHERE created<=? OR last_seen<=?",
                       (now-self.absolute, now-self.idle))
            if valid_token(previous):
                db.execute("DELETE FROM sessions WHERE token_hash=?", (token_hash(previous),))
            # Cap simultaneous sessions; oldest sessions revoked on reaching the limit.
            db.execute("""DELETE FROM sessions WHERE token_hash IN
                         (SELECT token_hash FROM sessions ORDER BY last_seen DESC, created DESC
                          LIMIT -1 OFFSET 7)""")
            token = secrets.token_urlsafe(32)
            db.execute("INSERT INTO sessions VALUES(?,?,?)", (token_hash(token), now, now))
            self._audit(db, "auth.login", "success", now)
            return "success", token

    def session(self, token):
        if not valid_token(token):
            return None
        now = int(self.clock())
        with self.connect() as db:
            row = db.execute("SELECT created,last_seen FROM sessions WHERE token_hash=?",
                             (token_hash(token),)).fetchone()
            if row is None or now < row["created"] or now < row["last_seen"] or (
                    now-row["created"] >= self.absolute or now-row["last_seen"] >= self.idle):
                return None
            # No resurrection if concurrently logged out.
            if now-row["last_seen"] >= 30:
                changed = db.execute(
                    "UPDATE sessions SET last_seen=? WHERE token_hash=? AND last_seen=?",
                    (now, token_hash(token), row["last_seen"])).rowcount
                if changed == 0:
                    return None
            return {"username": OWNER, "created_at": row["created"],
                    "absolute_expires_at": row["created"]+self.absolute,
                    "csrf_token": csrf(token)}

    def logout(self, token):
        now = int(self.clock())
        with self.connect() as db:
            db.execute("DELETE FROM sessions WHERE token_hash=?", (token_hash(token),))
            self._audit(db, "auth.logout", "success", now)

    def record_operation(self, worker, action, result):
        # Only server-side validated registry IDs, enum actions and fixed results.
        from control_protocol import ACTIONS, RESULTS, UNITS
        if worker not in UNITS or action not in ACTIONS or result not in (*RESULTS, "requested"):
            raise ValueError("Invalid audit event")
        with self.connect() as db:
            self._audit(db, f"worker.{worker}.{action}", result, int(self.clock()))

    def record_configuration(self, scope, action, result):
        from configuration_schema import SCOPES, CONFIG_RESULTS
        if scope not in SCOPES or action not in ("config_save","config_restore","config_backup") or result not in (*CONFIG_RESULTS,"requested"):
            raise ValueError("Invalid audit event")
        with self.connect() as db:
            self._audit(db, f"configuration.{scope}.{action}", result, int(self.clock()))

    def record_connection(self,worker,action,result):
        from control_protocol import UNITS, RESULTS
        if worker not in UNITS or action not in ("connection_probe","connection_select") or result not in (*RESULTS,"requested"):raise ValueError("Invalid audit event")
        with self.connect() as db:
            self._audit(db,f"connection.{worker}.{action}",result,int(self.clock()))

    def record_notification(self,action,result):
        from control_protocol import RESULTS
        if action not in ("notifications_save","notifications_test") or result not in (*RESULTS,"requested"):raise ValueError()
        with self.connect() as db:self._audit(db,"notification."+action,result,int(self.clock()))

    def record_maintenance(self,action,result):
        from control_protocol import RESULTS
        from maintenance_schema import ACTIONS
        if action not in (*ACTIONS,"cancel") or result not in (*RESULTS,"requested"):raise ValueError()
        with self.connect() as db:self._audit(db,"maintenance."+action,result,int(self.clock()))

    def audit(self):
        with self.connect() as db:
            return [dict(row) for row in db.execute(
                "SELECT id,at,event,result FROM audit ORDER BY id DESC LIMIT 100")]
