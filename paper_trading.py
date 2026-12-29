"""Persistent Dry-Run inventory for observed, fee-priced, two-leg opportunities."""

import notify_events as notify
from contextlib import closing
import csv
from datetime import datetime, timezone
from decimal import Decimal, localcontext
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

from arbitrage import ZERO, _money


ASSETS = {"NetSwap": {"METIS", "m.USDT"},
          "KuCoin": {"METIS", "USDT"}}


def default_shared_balances():
    """Owner-approved initial hypothetical inventory (a fresh mapping)."""
    return {"NetSwap":{"METIS":"3000","m.USDT":"5000","m.USDC":"5000"},
            "QuickSwap":{"ORBS":"100000","USDC.e":"5000","POL":"20"},
            "KuCoin":{"METIS":"3000","USDT":"15000","ORBS":"100000"}}


def read_balances(path):
    try:
        raw = json.loads(Path(path).read_text(), parse_float=Decimal)
        # Older paper files may include unrelated venues and exchange assets.
        # Only project active balances. Never rewrite the owner's source file.
        if not isinstance(raw, dict) or not ASSETS.keys() <= raw.keys():
            raise ValueError
        balances = {}
        for venue, required in ASSETS.items():
            amounts = raw[venue]
            allowed = required | {"KuCoin": {"KCS"}, "NetSwap": {"m.USDC"}}.get(venue, set())
            if venue == "KuCoin" and raw.keys() - ASSETS.keys():
                amounts = {key: value for key, value in amounts.items() if key in allowed}
            if not required <= amounts.keys() <= allowed:
                raise ValueError
            converted = {asset: Decimal(value) for asset, value in amounts.items()
                         if isinstance(value, (str, int, Decimal)) and type(value) is not bool}
            if len(converted) != len(amounts) or not all(_money(value) for value in converted.values()):
                raise ValueError
            balances[venue] = converted
        return balances
    except (OSError, ValueError, TypeError, AttributeError, ArithmeticError):
        raise ValueError("invalid Dry-Run balance file") from None


class PaperLedger:
    def __init__(self, path, balances, *, reset_on_shortfall=False, new_session=False):
        self.path = path
        self.reset_on_shortfall = reset_on_shortfall
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS paper_inventory (id INTEGER PRIMARY KEY, balances TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS paper_trades (observation TEXT PRIMARY KEY, "
                       "day TEXT NOT NULL, worker TEXT NOT NULL, pnl TEXT NOT NULL, detail TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS paper_initial_inventory "
                       "(id INTEGER PRIMARY KEY, balances TEXT NOT NULL)")
            initial = json.dumps(balances, default=str)
            insert = "INSERT OR REPLACE" if new_session else "INSERT OR IGNORE"
            db.execute(f"{insert} INTO paper_inventory VALUES (1, ?)", (initial,))
            db.execute(f"{insert} INTO paper_initial_inventory VALUES (1, ?)", (initial,))

            if not new_session and "m.USDC" in balances.get("NetSwap", {}):
                for table in ("paper_inventory", "paper_initial_inventory"):
                    raw, = db.execute(f"SELECT balances FROM {table} WHERE id=1").fetchone()
                    inventory = json.loads(raw)
                    if "m.USDC" not in inventory["NetSwap"]:
                        inventory["NetSwap"]["m.USDC"] = str(balances["NetSwap"]["m.USDC"])
                        db.execute(f"UPDATE {table} SET balances=? WHERE id=1", (json.dumps(inventory),))

    def inventory(self):
        with closing(sqlite3.connect(self.path)) as db:
            raw, = db.execute("SELECT balances FROM paper_inventory WHERE id=1").fetchone()
        return {venue: {asset: Decimal(value) for asset, value in balances.items()}
                for venue, balances in json.loads(raw).items()}

    @staticmethod
    def _apply(inventory, leg):
        balance = inventory[leg.venue]
        buy = leg.side == "buy"
        principal = leg.stable if buy else leg.base
        debit = leg.gross if buy else leg.target
        credit = leg.base if buy else leg.stable
        change = {principal: -debit, credit: leg.target if buy else leg.gross}
        for asset, fee in leg.asset_costs:
            change[asset] = change.get(asset, ZERO) - fee
        if any(balance.get(asset, ZERO) + delta < 0 for asset, delta in change.items()):
            return False
        for asset, delta in change.items():
            balance[asset] = balance.get(asset, ZERO) + delta
        return True

    def trade(self, worker, direction, buy, sell, result, threshold, clock, *, admitted=lambda: True, allow_reset=True):
        pnl = result.estimated_profit if result.estimated_profit is not None else result.profit
        if (pnl is None or pnl <= threshold or buy is None or sell is None
                or buy.asset_costs is None or sell.asset_costs is None
                or buy.funding_blocks or sell.funding_blocks):
            return "not_eligible"
        dex, cex = (sell, buy) if buy.venue == "KuCoin" else (buy, sell)
        observation = json.dumps([worker, direction, dex.source_timestamp, cex.source_timestamp,
                                  str(buy.target)])
        with closing(sqlite3.connect(self.path)) as db, db, localcontext() as precision:
            precision.prec = 100
            db.execute("BEGIN IMMEDIATE")
            if min(buy.expires, sell.expires) <= clock():
                return "expired"
            if db.execute("SELECT 1 FROM paper_trades WHERE observation = ?", (observation,)).fetchone():
                return "already_recorded"
            raw, = db.execute("SELECT balances FROM paper_inventory WHERE id = 1").fetchone()
            inventory = self._fill(raw, (dex, cex))
            reset = None
            if inventory is None and self.reset_on_shortfall and allow_reset:
                initial, = db.execute("SELECT balances FROM paper_initial_inventory WHERE id = 1").fetchone()
                inventory = self._fill(initial, (dex, cex))
                if inventory is not None:
                    reset = {"time": datetime.now(timezone.utc).isoformat(),
                             "before": json.loads(raw), "restored": json.loads(initial)}
            if inventory is None:
                return "insufficient_paper_funds"
            if min(buy.expires, sell.expires) <= clock():
                return "expired"
            if not admitted():
                return "blocked"
            stamp = datetime.now(timezone.utc)
            # SQLite row order is the simulated nonce sequence across both routes.
            simulated_nonce, = db.execute("SELECT COALESCE(MAX(rowid), 0) FROM paper_trades").fetchone()
            detail = {
                "simulated_nonce": simulated_nonce, "settlement": "atomic hypothetical two-leg fill",
                "time": stamp.isoformat(), "direction": direction, "volume": str(buy.target),
                "balance_reset": reset,
                "legs": [{"venue": leg.venue, "side": leg.side, "gross": leg.gross,
                          "stable": leg.stable, "costs": leg.asset_costs,
                          "quote_source": leg.source, "notes": leg.notes} for leg in (dex, cex)],
            }
            db.execute("INSERT INTO paper_trades VALUES (?, ?, ?, ?, ?)",
                       (observation, stamp.date().isoformat(), worker, str(pnl), json.dumps(detail, default=str)))
            db.execute("UPDATE paper_inventory SET balances = ? WHERE id = 1",
                       (json.dumps(inventory, default=str),))
        if notify.enabled() and "QuickSwap" in inventory:
            notify.emit("shared_trade",identity=sha256(observation.encode()).hexdigest()[:32],
                        pair=worker,status="COMPLETE",pnl=str(pnl))
        elif notify.enabled():
            notify.emit("trade", identity=stamp.isoformat(), pair=worker, status="COMPLETE",
                        before=notify.paper(json.loads(initial if reset else raw)),
                        after=notify.paper(inventory), price=str(cex.gross / cex.target))
        return "filled_dry_run"


    @classmethod
    def _fill(cls, raw, legs):
        inventory = {venue: {asset: Decimal(value) for asset, value in balances.items()}
                     for venue, balances in json.loads(raw).items()}
        for leg in legs:
            required = {}
            for asset, amount in leg.required:
                required[asset] = required.get(asset, ZERO) + amount
            if any(inventory[leg.venue].get(asset, ZERO) < value for asset, value in required.items()):
                return None
            if not cls._apply(inventory, leg):
                return None
        return inventory


def write_trades_csv(path, output):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        writer = csv.writer(output)
        writer.writerow(("time_utc", "worker", "direction", "volume", "dry_run_hash",
                         "pnl_usdt", "balance_reset_utc", "balances_before_reset", "balances_restored"))
        for observation, worker, pnl, raw in db.execute(
            "SELECT observation, worker, pnl, detail FROM paper_trades ORDER BY rowid"
        ):
            detail = json.loads(raw)
            reset = detail.get("balance_reset") or {}
            identity = sha256(f"{detail['time']}\n{observation}".encode()).hexdigest()
            writer.writerow((detail["time"], worker, detail["direction"], detail["volume"],
                             f"dry-{identity}", pnl, reset.get("time"),
                             json.dumps(reset["before"]) if reset else "",
                             json.dumps(reset["restored"]) if reset else ""))


def paper_summary(path):
    if not path.is_file():
        return None
    with closing(sqlite3.connect(path)) as db:
        rows = db.execute("SELECT day, worker, pnl FROM paper_trades ORDER BY day, worker").fetchall()
        inventory, = db.execute("SELECT balances FROM paper_inventory WHERE id = 1").fetchone()
    daily = {}
    for day, worker, pnl in rows:
        day_stats = daily.setdefault(day, {"trades": 0, "pnl_usdt": ZERO, "workers": {}})
        worker_stats = day_stats["workers"].setdefault(worker, {"trades": 0, "pnl_usdt": ZERO})
        for stats in (day_stats, worker_stats):
            stats["trades"] += 1
            stats["pnl_usdt"] += Decimal(pnl)
    return {"daily_utc": daily, "balances": json.loads(inventory)}
