"""Additive, host-fenced journal for NetSwap, QuickSwap and one KuCoin account.

The existing cross-venue tables/NetSwap claims are preserved. Polygon claims
and their corresponding arb_actions are committed in the same SQLite
rollback-journal transaction. No existing journal is created or erased.
"""
from dataclasses import asdict
from decimal import Decimal
import json
from pathlib import Path
import re
import stat
from time import time

from arbitrage import _money
from balance_manager import Resource, Requirement, startup_admitted
from dex.netswap.journal import NetSwapJournal
from dex.quickswap.config import PAIR
from dex.quickswap.proof import validate_proof
from execution_model import Actual, Policy

ROUTES = {"METIS": ("NetSwap", "METIS-USDT"),
          "METIS/m.USDC": ("NetSwap", "METIS-USDT"),
          "ORBS/USDC.e": ("QuickSwap", "ORBS-USDT")}


def _encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


class SharedJournal(NetSwapJournal):
    LEGACY = NetSwapJournal.LEGACY | {"quickswap": "quickswap_attempt"}
    REQUIRED = NetSwapJournal.REQUIRED | {"quickswap": {
        "wallet", "trade_id", "side", "number", "hash", "nonce", "tx", "anchor",
        "state", "settled", "base", "stable", "fee"}}
    families = tuple(LEGACY)

    def __init__(self, paths, account, ownership, *, read_only=False, wall=time):
        if not isinstance(account, str) or not re.fullmatch(r"[1-9][0-9]*", account):
            raise ValueError("canonical shared KuCoin account required")
        self.account, self.ownership, self.wall = account, ownership, wall
        # Resolve existing paths without any mutation, including on an invalid manifest.
        if Path(paths["quickswap"]).is_symlink():
            raise ValueError("Polygon journal cannot be a symbolic link")
        super().__init__(paths, read_only=True)
        polygon = self.paths["quickswap"]
        if polygon in (self.paths["netswap"], self.path):
            raise ValueError("Polygon journal requires its own existing database")
        import os
        info = polygon.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                or info.st_mode & 0o077):
            raise ValueError("Polygon journal must be an owner-private regular file")
        if not startup_admitted(self.inspect, families=self.families):
            raise ValueError("incomplete or unlinked shared journal history")
        if read_only:
            return
        if self.ownership() is not True:
            raise RuntimeError("shared execution ownership unavailable")
        # Existing two-family schema upgrades are additive, reusing original tables.
        super().__init__(paths, read_only=False)
        with self._connect(self.path) as db:
            self._attach_polygon(db)
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS arb_shared_account (
                singleton INTEGER PRIMARY KEY CHECK(singleton=1), account TEXT NOT NULL)""")
            db.execute("INSERT OR IGNORE INTO arb_shared_account VALUES (1,?)", (account,))
            if db.execute("SELECT account FROM arb_shared_account WHERE singleton=1").fetchone()[0] != account:
                raise ValueError("shared account cannot be changed implicitly")
            db.execute("""CREATE TABLE IF NOT EXISTS arb_shared_trades (
                trade TEXT PRIMARY KEY REFERENCES arb_trades(id), requirements TEXT NOT NULL,
                completion TEXT NOT NULL, attempts INTEGER NOT NULL, retry REAL NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS arb_shared_settled (
                trade TEXT NOT NULL, seq INTEGER NOT NULL, stamp REAL NOT NULL,
                PRIMARY KEY(trade,seq), FOREIGN KEY(trade,seq) REFERENCES arb_actions(trade,seq))""")
            db.execute("""CREATE TABLE IF NOT EXISTS polygon.quickswap_integrated (
                singleton INTEGER PRIMARY KEY CHECK(singleton=1), account TEXT NOT NULL)""")
            db.execute("INSERT OR IGNORE INTO polygon.quickswap_integrated VALUES (1,?)", (account,))
            if db.execute("SELECT account FROM polygon.quickswap_integrated WHERE singleton=1").fetchone()[0] != account:
                raise ValueError("Polygon journal belongs to another shared account")
        if not startup_admitted(self.inspect, families=self.families):
            raise ValueError("shared journal initialization verification failed")

    def _owned(self):
        if self.read_only or self.ownership() is not True:
            raise RuntimeError("shared execution ownership unavailable")

    @staticmethod
    def _exists(db, name, schema="main"):
        return db.execute(f"SELECT 1 FROM {schema}.sqlite_master WHERE type='table' AND name=?",
                          (name,)).fetchone() is not None

    def _attach_polygon(self, db, *, read_only=False):
        db.execute("ATTACH DATABASE ? AS polygon", (self.paths["quickswap"].as_uri() +
                   ("?mode=ro" if read_only else "?mode=rw"),))
        if not read_only:
            for schema in ("main", "polygon"):
                if db.execute(f"PRAGMA {schema}.journal_mode").fetchone()[0] != "delete":
                    raise RuntimeError("atomic Polygon linkage requires rollback journals")
            db.execute("PRAGMA polygon.synchronous=FULL")

    def _inspect_venue(self, db, name, table):
        if name == "quickswap":
            return self._inspect_polygon()
        if name == "kucoin":
            if self._exists(db, "arb_shared_account"):
                account = db.execute("SELECT singleton,account FROM arb_shared_account").fetchall()
                if len(account) != 1 or tuple(account[0]) != (1, self.account):
                    return "account_mismatch"
                if not all(self._exists(db, t) for t in ("arb_shared_trades", "arb_shared_settled")):
                    return "incomplete_schema"
                # Every new shared order must retain the exact frozen completion proof.
                for row in db.execute("""SELECT a.identity,a.intent,s.completion FROM arb_actions a
                        JOIN arb_shared_trades s ON s.trade=a.trade WHERE a.venue='KuCoin'"""):
                    frozen = json.loads(row["completion"])
                    if frozen != {"identity": row["identity"], "proof": json.loads(row["intent"])}:
                        return "inconsistent_order_link"
            if self._exists(db, "arb_trades"):
                for row in db.execute("SELECT worker,resources FROM arb_trades WHERE state NOT IN (?,?,?,?,?)",
                                      self.TERMINAL):
                    if row["worker"] not in ROUTES:
                        return "unrecognized_route"
                    if any(key["venue"] == "KUCOIN" and key["account"] != self.account
                           for key in json.loads(row["resources"])):
                        return "account_mismatch"
        return super()._inspect_venue(db, name, table)

    def _inspect_polygon(self):
        with self._connect(self.path) as db:
            self._attach_polygon(db, read_only=True)
            db.execute("BEGIN")
            if db.execute("PRAGMA polygon.user_version").fetchone()[0] != 1:
                return "incomplete_schema"
            indexes={r[1]:(r[2],r[4]) for r in db.execute("PRAGMA polygon.index_list(quickswap_attempt)")}
            if indexes.get("quickswap_pending")!=(1,1) or sum(u and not p for u,p in indexes.values())!=3:
                return "incomplete_schema"
            marker = self._exists(db, "quickswap_integrated", "polygon")
            shared = self._exists(db, "arb_shared_account")
            if marker != shared:
                return "inconsistent_shared_ownership"
            if marker:
                binding = db.execute("SELECT singleton,account FROM polygon.quickswap_integrated").fetchall()
                if len(binding) != 1 or tuple(binding[0]) != (1, self.account):
                    return "account_mismatch"
            rows = db.execute("SELECT * FROM polygon.quickswap_attempt").fetchall()
            if not self._exists(db, "arb_actions"):
                return "legacy_unlinked" if rows else "complete_resolved"
            for row in rows:
                linked = db.execute("""SELECT a.*,t.worker FROM arb_actions a JOIN arb_trades t ON t.id=a.trade
                    WHERE a.trade=? AND a.venue='QuickSwap' AND a.identity=?""",
                    (row["trade_id"], row["hash"])).fetchone()
                if not marker or not linked or linked["worker"] != "ORBS/USDC.e":
                    return "legacy_unlinked"
                proof = json.loads(linked["intent"])
                tx, wallet, _ = validate_proof(row["hash"], proof)
                if (wallet != row["wallet"] or str(tx["nonce"]) != row["nonce"]
                        or tx != json.loads(row["tx"]) or proof["nonce_block"] != row["anchor"]
                        or proof["side"].upper() != row["side"] or linked["seq"] + 1 != row["number"]):
                    return "inconsistent_nonce_link"
                if linked["actual"] is None:
                    if row["state"] != "UNKNOWN":
                        return "inconsistent_nonce_link"
                else:
                    actual = Actual.read(json.loads(linked["actual"]))
                    base, stable, fee = self._polygon_amounts(actual, proof)
                    if (row["state"] != ("SUCCESS" if actual.status == "success" else "FAILED")
                            or (int(row["base"]), int(row["stable"]), int(row["fee"])) != (base, stable, fee)
                            or row["settled"] is None):
                        return "inconsistent_nonce_link"
            if db.execute("""SELECT 1 FROM arb_actions a LEFT JOIN polygon.quickswap_attempt q ON q.hash=a.identity
                             WHERE a.venue='QuickSwap' AND q.hash IS NULL LIMIT 1""").fetchone():
                return "inconsistent_nonce_link"
            return "complete_resolved"

    def start(self, *args, **kwargs):
        raise RuntimeError("shared admission requires frozen completion and durable reservation")

    def start_shared(self, identity, worker, side, policy, resources, baseline, floors,
                     requirements, completion, attempts, retry):
        self._owned()
        if (worker not in ROUTES or side not in ("buy", "sell") or not isinstance(policy, Policy)
                or not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", identity)
                or type(attempts) is not int or attempts not in (1, 2)
                or type(retry) is not int or retry < 1
                or not requirements or any(not isinstance(r, Requirement) or r.resource not in resources
                  or not all(_money(v) for v in (r.principal, r.maximum_fee, r.protected))
                  for r in requirements)
                or any(r.venue == "KUCOIN" and r.account != self.account for r in resources)):
            raise ValueError("invalid shared admission")
        self._validate_completion(worker, side, policy.amount, completion["identity"], completion["proof"])
        with self._connect(self.path) as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM arb_trades WHERE state NOT IN (?,?,?,?,?) LIMIT 1",
                          self.TERMINAL).fetchone():
                raise RuntimeError("another financial trade or unresolved exposure owns admission")
            db.execute("""INSERT INTO arb_trades(id,worker,side,policy,resources,state,baseline,floors)
                VALUES (?,?,?,?,?,'ACTIVE',?,?)""",
                (identity, worker, side, _encode(policy.record()), _encode([asdict(r) for r in resources]),
                 _encode(baseline), _encode([[asdict(r),str(v)] for r,v in floors.items()])))
            db.execute("INSERT INTO arb_dashboard_times(trade,started_at) VALUES (?,?)", (identity, self.wall()))
            db.execute("INSERT INTO arb_shared_trades VALUES (?,?,?,?,?)", (identity,
                _encode([{"resource": asdict(r.resource), "principal": str(r.principal),
                          "maximum_fee": str(r.maximum_fee), "protected": str(r.protected)}
                         for r in requirements]), _encode(completion), attempts, retry))

    def shared(self, identity):
        with self._connect(self.path) as db:
            return db.execute("SELECT * FROM arb_shared_trades WHERE trade=?", (identity,)).fetchone()

    def settled_at(self, trade, seq):
        with self._connect(self.path) as db:
            row = db.execute("SELECT stamp FROM arb_shared_settled WHERE trade=? AND seq=?",
                             (trade, seq)).fetchone()
            return row[0] if row else None

    def _validate_completion(self, worker, side, amount, identity, proof):
        p = proof["payload"]
        if (proof["account"] != self.account or p["clientOid"] != identity
                or not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", identity)
                or p["symbol"] != ROUTES[worker][1] or p["side"] != ("sell" if side == "buy" else "buy")
                or p["type"] != "limit" or p["timeInForce"] != "FOK"
                or Decimal(proof["net"]) != amount or not all(_money(Decimal(p[k]), positive=True)
                                                           for k in ("price", "size"))):
            raise ValueError("invalid frozen KuCoin FOK")

    def _sequence(self, db, trade, seq, venue, identity, operation, proof):
        row = db.execute("""SELECT t.*,s.attempts,s.retry,s.completion FROM arb_trades t
            JOIN arb_shared_trades s ON t.id=s.trade WHERE t.id=? AND t.state='ACTIVE'""", (trade,)).fetchone()
        if row is None:
            raise RuntimeError("shared trade not admitted")
        actions = db.execute("SELECT * FROM arb_actions WHERE trade=? ORDER BY seq", (trade,)).fetchall()
        if len(actions) != seq:
            raise RuntimeError("shared action sequence invalid")
        dex, _ = ROUTES[row["worker"]]
        amount = Decimal(json.loads(row["policy"])["amount"])
        if venue == dex and operation == "swap":
            if seq == 0:
                pass
            elif seq == 1 and row["attempts"] == 2 and actions[0]["venue"] == dex and actions[0]["actual"]:
                prior = Actual.read(json.loads(actions[0]["actual"]))
                old = json.loads(actions[0]["intent"])
                stamp = db.execute("SELECT stamp FROM arb_shared_settled WHERE trade=? AND seq=0",
                                   (trade,)).fetchone()
                if (prior.status != "failed" or prior.net or not stamp or self.wall() < stamp[0]+row["retry"]
                        or old["wallet"] != proof["wallet"] or proof["nonce"] <= old["nonce"]):
                    raise RuntimeError("shared retry lacks finalized failure, delay or new nonce")
            else:
                raise RuntimeError("shared DEX attempt limit or unresolved first leg")
            if proof["side"] != row["side"]:
                raise ValueError("DEX side differs from admission")
            if dex == "QuickSwap" and Decimal(proof["amount"]) / 10**PAIR.base_decimals != amount:
                raise ValueError("DEX amount differs from admission")
            if dex == "NetSwap" and Decimal(proof["base"]) / 10**18 != amount:
                raise ValueError("DEX amount differs from admission")
        elif venue == "KuCoin" and operation == "fok":
            self._validate_completion(row["worker"], row["side"], amount, identity, proof)
            if json.loads(row["completion"]) != {"identity": identity, "proof": proof}:
                raise RuntimeError("KuCoin FOK differs from frozen admission")
            if not actions or any(a["venue"] != dex or not a["actual"] for a in actions):
                raise RuntimeError("KuCoin FOK requires all prior DEX evidence")
            actuals = [Actual.read(json.loads(a["actual"])) for a in actions]
            if sum(a.status == "success" and a.net == amount for a in actuals) != 1 or any(
                    a.status not in ("success", "failed") or (a.status == "failed" and a.net) for a in actuals):
                raise RuntimeError("KuCoin FOK requires one exact confirmed DEX success")
        else:
            raise RuntimeError("invalid shared venue or operation")

    def intent(self, trade, seq, venue, identity, operation, proof, observation):
        self._owned()
        with self._connect(self.path) as db:
            if venue == "NetSwap":
                # Existing nonce linkage attaches its DB and begins the transaction.
                super()._claim(db, venue, identity, proof, trade)
            elif venue == "QuickSwap":
                tx, wallet, _ = validate_proof(identity, proof)
                self._attach_polygon(db)
                db.execute("BEGIN IMMEDIATE")
                last = db.execute("SELECT nonce,state FROM polygon.quickswap_attempt WHERE wallet=?", (wallet,)).fetchall()
                if any(r["state"] == "UNKNOWN" for r in last) or (last and tx["nonce"] <= max(int(r["nonce"]) for r in last)):
                    raise RuntimeError("unresolved or reused Polygon nonce")
                db.execute("""INSERT INTO polygon.quickswap_attempt
                    (wallet,trade_id,side,number,hash,nonce,tx,anchor,state)
                    VALUES (?,?,?,?,?,?,?,?,'UNKNOWN')""",
                    (wallet, trade, proof["side"].upper(), seq+1, identity, str(tx["nonce"]),
                     _encode(tx), proof["nonce_block"]))
            elif venue == "KuCoin":
                db.execute("BEGIN IMMEDIATE")
            else:
                raise ValueError("unknown venue")
            self._sequence(db, trade, seq, venue, identity, operation, proof)
            db.execute("INSERT INTO arb_actions(trade,seq,venue,identity,operation,intent,observation) VALUES (?,?,?,?,?,?,?)",
                       (trade, seq, venue, identity, operation, _encode(proof), _encode(observation)))

    @staticmethod
    def _polygon_amounts(actual, proof):
        if actual.status not in ("success", "failed") or actual.venue_id != proof["signed_hash"]:
            raise ValueError("invalid Polygon actual")
        _,wallet,valuation=validate_proof(proof["signed_hash"],proof)
        if (actual.valuation != valuation or actual.cash_valuation is not None
                or len(actual.fees)!=1 or actual.fees[0][0]!="POL"
                or any(r.venue!="QUICKSWAP" or r.network!="POLYGON-137" or r.account!=wallet
                       for r,_ in actual.deltas)
                or actual.status=="success" and (actual.cash>=0 if proof["side"]=="buy" else actual.cash<=0)):
            raise ValueError("invalid Polygon actual attribution")
        native = sum(v for a,v in actual.fees if a == "POL")
        values = (actual.net * 10**PAIR.base_decimals, abs(actual.cash) * 10**PAIR.quote_decimals,
                  native * 10**18)
        if any(not _money(v) or v != int(v) for v in values):
            raise ValueError("invalid Polygon settlement precision")
        base, stable, fee = map(int, values)
        if (not 0 < fee <= proof["maximum"] or actual.status == "success" and (
                base != proof["amount"] or not stable or (stable > proof["limit"] if proof["side"] == "buy"
                                                          else stable < proof["limit"]))
                or actual.status == "failed" and (base or stable)):
            raise ValueError("Polygon actual exceeds frozen proof")
        expected={"POL":-native}
        if actual.status=="success":
            expected.update({"ORBS":actual.net if proof["side"]=="buy" else -actual.net,
                             "USDC.E":actual.cash})
        observed={}
        for resource,amount in actual.deltas:
            observed[resource.asset]=observed.get(resource.asset,Decimal(0))+amount
        if observed!=expected:
            raise ValueError("Polygon signed receipt deltas do not match actual")
        return base, stable, fee

    def actual(self, trade, seq, actual):
        self._owned()
        verified = Actual.read(actual)
        with self._connect(self.path) as db:
            action = db.execute("SELECT * FROM arb_actions WHERE trade=? AND seq=?", (trade,seq)).fetchone()
            if action is None or action["actual"] is not None:
                raise RuntimeError("action missing or already settled")
            if action["venue"] == "QuickSwap":
                self._attach_polygon(db)
                db.execute("BEGIN IMMEDIATE")
                base, stable, fee = self._polygon_amounts(verified, json.loads(action["intent"]))
                changed = db.execute("""UPDATE polygon.quickswap_attempt SET state=?,settled=?,base=?,stable=?,fee=?
                    WHERE hash=? AND trade_id=? AND state='UNKNOWN'""", ("SUCCESS" if verified.status == "success"
                    else "FAILED", self.wall(), str(base), str(stable), str(fee), action["identity"], trade))
                if changed.rowcount != 1:
                    raise RuntimeError("Polygon claim missing or already settled")
            elif action["venue"] == "NetSwap":
                super()._settle(db, action, actual)
            elif action["venue"] == "KuCoin":
                db.execute("BEGIN IMMEDIATE")
                if db.execute("""SELECT 1 FROM arb_actions WHERE venue='KuCoin' AND actual IS NOT NULL
                         AND json_extract(actual,'$.venue_id')=? LIMIT 1""", (verified.venue_id,)).fetchone():
                    raise RuntimeError("duplicate verified exchange order identity")
            else:
                raise RuntimeError("unknown settlement venue")
            if db.execute("UPDATE arb_actions SET actual=? WHERE trade=? AND seq=? AND actual IS NULL",
                          (_encode(actual), trade, seq)).rowcount != 1:
                raise RuntimeError("action already settled")
            if db.execute("SELECT 1 FROM arb_shared_trades WHERE trade=?", (trade,)).fetchone():
                db.execute("INSERT INTO arb_shared_settled VALUES (?,?,?)", (trade,seq,self.wall()))

    def finish(self, trade, state, realized=None, disposition=None):
        self._owned()
        # Shared unsettled exposure never becomes an automatically released
        # terminal INCOMPLETE_FINAL. It remains open for reviewed disposition.
        if self.shared(trade) and state not in ("COMPLETE","FAILED","ABORTED","INCOMPLETE"):
            raise ValueError("invalid shared trade disposition")
        if self.shared(trade) and state in ("COMPLETE","FAILED"):
            actions = self.actions(trade)
            if not actions or any(a["actual"] is None for a in actions):
                raise RuntimeError("unresolved action prevents terminal state")
            actuals = [Actual.read(json.loads(a["actual"])) for a in actions]
            if state == "FAILED" and any(a.status != "failed" or a.net for a in actuals):
                raise RuntimeError("exposure cannot be released")
            if state == "COMPLETE" and (actions[-1]["venue"] != "KuCoin"
                    or actuals[-1].status != "success"
                    or sum(a.status == "success" and a.net == actuals[-1].net for a in actuals[:-1]) != 1
                    or any(a.status == "partial" for a in actuals)):
                raise RuntimeError("paired settlement incomplete")
        return super().finish(trade, state, realized, disposition)
