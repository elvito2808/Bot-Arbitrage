"""Persistent Dry-Run inventory for observed, fee-priced, two-leg opportunities."""

from contextlib import closing
from datetime import datetime, timezone
from decimal import Decimal, localcontext
import json
from pathlib import Path
import sqlite3

from arbitrage import ZERO, _money


ASSETS = {"SaucerSwap": {"HBAR", "USDC"}, "NetSwap": {"METIS", "m.USDT"},
          "KuCoin": {"HBAR", "METIS", "USDT"}}


def read_balances(path):
    try:
        raw = json.loads(Path(path).read_text(), parse_float=Decimal)
        if set(raw) != ASSETS.keys():
            raise ValueError
        balances = {}
        for venue, required in ASSETS.items():
            amounts = raw[venue]
            allowed = required | ({"KCS"} if venue == "KuCoin" else set())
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
    def __init__(self, path, balances):
        self.path = path
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS paper_inventory (id INTEGER PRIMARY KEY, balances TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS paper_trades (observation TEXT PRIMARY KEY, "
                       "day TEXT NOT NULL, worker TEXT NOT NULL, pnl TEXT NOT NULL, detail TEXT NOT NULL)")
            db.execute("INSERT OR IGNORE INTO paper_inventory VALUES (1, ?)", (json.dumps(balances, default=str),))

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

    def trade(self, worker, direction, buy, sell, result, threshold, clock):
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
            inventory = {venue: {asset: Decimal(value) for asset, value in balances.items()}
                         for venue, balances in json.loads(raw).items()}
            # Reuse the existing prefunding constraints, including the native reserve.
            for leg in (dex, cex):
                required = {}
                for asset, amount in leg.required:
                    required[asset] = required.get(asset, ZERO) + amount
                if any(inventory[leg.venue].get(asset, ZERO) < value for asset, value in required.items()):
                    return "insufficient_paper_funds"
                if not self._apply(inventory, leg):
                    return "insufficient_paper_funds"
            stamp = datetime.now(timezone.utc)
            detail = {
                "time": stamp.isoformat(), "direction": direction, "volume": str(buy.target),
                "legs": [{"venue": leg.venue, "side": leg.side, "gross": leg.gross,
                          "stable": leg.stable, "costs": leg.asset_costs,
                          "quote_source": leg.source, "notes": leg.notes} for leg in (dex, cex)],
            }
            db.execute("INSERT INTO paper_trades VALUES (?, ?, ?, ?, ?)",
                       (observation, stamp.date().isoformat(), worker, str(pnl), json.dumps(detail, default=str)))
            db.execute("UPDATE paper_inventory SET balances = ? WHERE id = 1",
                       (json.dumps(inventory, default=str),))
        return "filled_dry_run"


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
