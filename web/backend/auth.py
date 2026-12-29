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
MFA_SCHEMA = """
CREATE TABLE IF NOT EXISTS mfa (id INTEGER PRIMARY KEY CHECK(id=1), secret BLOB NOT NULL, counter INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS session_security (token_hash TEXT PRIMARY KEY REFERENCES sessions(token_hash) ON DELETE CASCADE, fresh_at INTEGER NOT NULL);
"""

def totp(secret, counter):
    digest = hmac.new(secret, counter.to_bytes(8, "big"), hashlib.sha1).digest()
    offset = digest[-1] & 15
    return f"{(int.from_bytes(digest[offset:offset+4], 'big') & 0x7fffffff) % 1000000:06d}"

def matching_counter(secret, otp, now, previous=-1):
    if not isinstance(otp, str) or len(otp)!=6 or not otp.isascii() or not otp.isdigit():
        return None
    for counter in range(now//30+1, max(-1,now//30-2), -1):
        if counter>previous and hmac.compare_digest(totp(secret,counter),otp):
            return counter
    return None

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
    def __init__(self, state, idle=1800, absolute=28800, clock=time.time, require_mfa=False):
        private_path(state, directory=True)
        self.path = state / "web-dashboard.sqlite3"
        private_path(self.path)
        self.clock, self.idle, self.absolute = clock, idle, absolute
        self.require_mfa = require_mfa
        # Additive migration; preserve password and existing audit.
        with self.connect() as db:
            row = db.execute("SELECT salt,digest FROM owner WHERE id=1").fetchone()
            if row is None or len(row[0]) != 32 or len(row[1]) != 32:
                raise ValueError("Dashboard owner is not provisioned.")
            db.executescript(MFA_SCHEMA)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def _audit(self, db, event, result, at):
        db.execute("INSERT INTO audit(at,event,result) VALUES(?,?,?)", (at, event, result))

    def _attempt(self, db, now):
        db.execute("DELETE FROM attempts WHERE at<=?", (now-WINDOW,))
        if db.execute("SELECT COUNT(*) FROM attempts").fetchone()[0] >= MAX_ATTEMPTS:
            return False
        db.execute("INSERT INTO attempts VALUES(?)", (now,))
        return True

    def _password_ok(self, db, password):
        salt, expected = db.execute("SELECT salt,digest FROM owner WHERE id=1").fetchone()
        return hmac.compare_digest(derive(password,salt),expected)

    def _verify(self, db, password, otp, now, username=OWNER):
        if not self._password_ok(db,password) or username != OWNER:
            return False, False
        mfa = db.execute("SELECT secret,counter FROM mfa WHERE id=1").fetchone()
        if mfa is None:
            return not self.require_mfa, False
        counter = matching_counter(mfa[0],otp,now,mfa[1])
        if counter is None:
            return False, False
        db.execute("UPDATE mfa SET counter=? WHERE id=1",(counter,))
        return True, True

    def enroll(self, password, secret, otp, replace=False):
        now = int(self.clock())
        if len(secret)!=20:
            raise ValueError("Invalid seed")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if not self._password_ok(db,password):
                raise ValueError("Invalid owner password")
            exists = db.execute("SELECT 1 FROM mfa").fetchone() is not None
            if exists != replace:
                raise ValueError("Use explicit recovery for existing MFA")
            counter = matching_counter(secret,otp,now)
            if counter is None:
                raise ValueError("Invalid authenticator code")
            db.execute("INSERT OR REPLACE INTO mfa VALUES(1,?,?)",(secret,counter))
            db.execute("DELETE FROM sessions")
            self._audit(db,"auth.mfa.replace" if replace else "auth.mfa.enroll","success",now)

    def login(self, username, password, previous=None, otp=None):
        now = int(self.clock())
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if not self._attempt(db,now):
                return "limited", None
            ok, verified = self._verify(db,password,otp,now,username)
            if not ok:
                self._audit(db,"auth.login","denied",now)
                return "denied",None
            db.execute("DELETE FROM sessions WHERE created<=? OR last_seen<=?",
                       (now-self.absolute,now-self.idle))
            if valid_token(previous):
                db.execute("DELETE FROM sessions WHERE token_hash=?",(token_hash(previous),))
            db.execute("""DELETE FROM sessions WHERE token_hash IN
                         (SELECT token_hash FROM sessions ORDER BY last_seen DESC, created DESC
                          LIMIT -1 OFFSET 7)""")
            token = secrets.token_urlsafe(32)
            digest = token_hash(token)
            db.execute("INSERT INTO sessions VALUES(?,?,?)",(digest,now,now))
            if verified:
                db.execute("INSERT INTO session_security VALUES(?,?)",(digest,now))
            self._audit(db,"auth.login","success",now)
            return "success",token

    def _session(self, db, token, now):
        if not valid_token(token):
            return None
        row = db.execute("""SELECT created,last_seen,fresh_at FROM sessions
                          LEFT JOIN session_security USING(token_hash) WHERE token_hash=?""",
                         (token_hash(token),)).fetchone()
        enabled = db.execute("SELECT 1 FROM mfa").fetchone() is not None
        if row is None or now < row["created"] or now < row["last_seen"] or (
            now-row["created"] >= self.absolute or now-row["last_seen"] >= self.idle):
            return None
        # Keep the existing persisted MFA proof for upgrade/rollback compatibility.
        # It proves login with MFA for this session; it is not a second expiry.
        if (enabled or self.require_mfa) and (not enabled or row["fresh_at"] is None):
            return None
        return row,enabled

    def session(self, token):
        now = int(self.clock())
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            found = self._session(db,token,now)
            if not found:
                return None
            row,enabled = found
            seen = row["last_seen"]
            if now-seen>=30:
                db.execute("UPDATE sessions SET last_seen=? WHERE token_hash=?",(now,token_hash(token)))
                seen=now
            return {"username":OWNER,"created_at":row["created"],
                    "absolute_expires_at":row["created"]+self.absolute,
                    "idle_expires_at":seen+self.idle,"mfa_enabled":enabled,
                    "csrf_token":csrf(token)}

    def reauth(self, token, password, otp):
        # Compatibility for older clients and the installed F10 proxy.
        # No privileged-action timer is created or renewed.
        now=int(self.clock())
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if not self._session(db,token,now):
                return "denied"
            if not self._attempt(db,now):
                return "limited"
            ok,verified=self._verify(db,password,otp,now)
            if ok and verified:
                db.execute("UPDATE session_security SET fresh_at=? WHERE token_hash=?",(now,token_hash(token)))
            self._audit(db,"auth.reauth","success" if ok else "denied",now)
            return "success" if ok else "denied"

    def sessions(self, token):
        now=int(self.clock())
        with self.connect() as db:
            if not self._session(db,token,now):
                return []
            return [{"id":token_hash(r["token_hash"]),"current":r["token_hash"]==token_hash(token),
                     "created_at":r["created"],"last_seen":r["last_seen"]}
                    for r in db.execute("SELECT * FROM sessions WHERE created>? AND last_seen>? ORDER BY created DESC",
                                        (now-self.absolute,now-self.idle))]

    def revoke(self, token, session_id=None):
        now=int(self.clock())
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if not self._session(db,token,now):
                return False
            for row in db.execute("SELECT token_hash FROM sessions").fetchall():
                digest=row[0]
                if digest!=token_hash(token) and (session_id is None or token_hash(digest)==session_id):
                    db.execute("DELETE FROM sessions WHERE token_hash=?",(digest,))
            self._audit(db,"auth.sessions.revoke","success",now)
            return True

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
