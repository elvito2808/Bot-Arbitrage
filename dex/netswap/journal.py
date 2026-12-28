"""Atomic linkage between shared trades and NetSwap nonce claims."""

import json
import re

from execution_journal import ExecutionJournal
from .client import Intent
from .config import CHAIN_ID
from .execution import Journal as MetisJournal, intent_hash


class NetSwapJournal(ExecutionJournal):
    LEGACY = {"netswap": "netswap", "kucoin": "kucoin_orders"}
    REQUIRED = {
        "netswap": {"hash", "wallet", "nonce", "intent", "state"},
        "kucoin": {"client_oid", "intent", "state", "order_id", "outcome"},
    }

    def __init__(self, paths, *, read_only=False):
        if not read_only and "quickswap" not in self.LEGACY:
            super().__init__(paths,read_only=True)
            with self._connect(self.path) as db:
                if db.execute("SELECT 1 FROM sqlite_master WHERE name='arb_shared_account'").fetchone():
                    raise RuntimeError("shared coordinator owns the execution journal")
        super().__init__(paths,read_only=read_only)

    def _inspect_venue(self, db, name, table):
        if name == "netswap":
            return self._inspect_metis()
        if (name == "kucoin" and "quickswap" not in self.LEGACY
                and db.execute("SELECT 1 FROM sqlite_master WHERE name='arb_shared_account'").fetchone()):
            return "shared_coordinator_required"
        return super()._inspect_venue(db, name, table)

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
            # A replacement has a separate signed identity but shares the wallet/nonce claim.
            replacements = db.execute(f"""SELECT a.trade, a.seq, a.identity, a.intent, p.intent, n.intent
                FROM main.arb_actions a
                LEFT JOIN {table} own ON own.hash=a.identity
                LEFT JOIN main.arb_actions p ON p.trade=a.trade AND p.seq=0 AND p.venue='NetSwap'
                LEFT JOIN {table} n ON n.hash=p.identity
                WHERE a.venue='NetSwap' AND own.hash IS NULL""").fetchall()
            for trade, seq, identity, intent, original, claim in replacements:
                if seq != 1 or not original or not claim or json.loads(claim).get("integrated_trade") != trade:
                    return "inconsistent_nonce_link"
                proof, prior = json.loads(intent), json.loads(original)
                self._validate_nonce(identity, proof)
                if (prior["wallet"], prior["nonce"]) != (proof["wallet"], proof["nonce"]):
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
                if not actual and state == "RETRY_PENDING":
                    retry = db.execute("""SELECT 1 FROM main.arb_actions WHERE trade=? AND seq=1
                                          AND venue='NetSwap'""", (trade,)).fetchone()
                    if retry:
                        continue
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

    def _claim(self, db, venue, identity, proof, trade):
        if venue == "NetSwap":
            self._validate_nonce(identity, proof)
            table = self._metis_table(db)
            db.execute("BEGIN IMMEDIATE")
            previous = db.execute("""SELECT identity, intent FROM arb_actions
                                     WHERE trade=? AND seq=0 AND venue='NetSwap' AND actual IS NULL""",
                                  (trade,)).fetchone()
            if previous:
                prior = json.loads(previous["intent"])
                if (prior["wallet"], prior["nonce"]) == (proof["wallet"], proof["nonce"]):
                    return  # Keep the existing unique claim and journal the second hash in arb_actions.
                if prior["wallet"] != proof["wallet"] or proof["nonce"] != prior["nonce"] + 1:
                    raise ValueError("unlinked retry")
                updated = db.execute(f"UPDATE {table} SET state='RETRY_PENDING' WHERE hash=? AND state='UNKNOWN'",
                                     (previous["identity"],))
                if updated.rowcount != 1:
                    raise ValueError("retry already recorded")
            MetisJournal.claim(db, table, identity, proof["wallet"], proof["nonce"],
                               proof | {"integrated_trade": trade}, retry=bool(previous))

    def _settle(self, db, action, actual):
        if action and action["venue"] == "NetSwap":
            table = self._metis_table(db)
            db.execute("BEGIN IMMEDIATE")
            status = "SUCCESS" if actual["status"] == "success" else "FAILED"
            changed = db.execute(f"UPDATE {table} SET state=? WHERE hash=? AND state IN ('UNKNOWN','RETRY_PENDING')",
                                 (status, action["identity"]))
            if changed.rowcount != 1:
                replacement = db.execute(f"""SELECT a.intent, p.intent FROM arb_actions a
                    JOIN arb_actions p ON p.trade=a.trade AND p.seq=0 AND p.venue='NetSwap'
                    JOIN {table} n ON n.hash=p.identity
                    WHERE a.venue='NetSwap' AND a.identity=? AND a.seq=1""", (action["identity"],)).fetchone()
                if not replacement or not self._same_nonce(*replacement):
                    raise RuntimeError("Metis nonce claim missing or already terminal")

    @staticmethod
    def _same_nonce(first, second):
        a, b = json.loads(first), json.loads(second)
        return (a["wallet"], a["nonce"]) == (b["wallet"], b["nonce"])
