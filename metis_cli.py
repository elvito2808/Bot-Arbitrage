"""Local operator menu for the systemd-owned METIS service."""
from contextlib import closing
from decimal import Decimal
import fcntl
import json
import os
from pathlib import Path
import sqlite3
import subprocess
from tempfile import NamedTemporaryFile

from metis_service import config, reconciled_history, service_ownership
from paper_trading import paper_summary

UNIT = "metis-bot.service"
CONFIG = Path("/etc/metis-bot/service.json")
STATE = Path("/var/lib/metis-bot")
ACTIONS = {"1": "start", "2": "stop", "3": "restart", "4": "status"}


def edit(path, field, value, *, mode_change=False):
    with path.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        raw = json.loads(path.read_text())
        target = raw
        if field.startswith("usdc."):
            field = field.removeprefix("usdc.")
            if field not in {"amount", "profit_threshold", "enabled"}:
                raise ValueError("unsupported m.USDC setting")
            target = raw.setdefault("usdc", {"enabled": False})
        if field == "enabled":
            if value.lower() not in {"true", "false"}:
                raise ValueError("enabled must be true or false")
            value = value.lower() == "true"
        elif field in {"interval", "retry_interval", "balance_interval"}:
            value = int(value)
        elif field == "mode" and mode_change:
            if value not in {"Normal", "Dry-Run"}:
                raise ValueError("invalid mode")
        elif field not in {"amount", "profit_threshold", "max_loss"}:
            raise ValueError("unsupported setting")
        target[field] = value
        stat = path.stat()
        with NamedTemporaryFile("w", dir=path.parent, delete=False) as tmp:
            candidate = Path(tmp.name)
            try:
                json.dump(raw, tmp, indent=2)
                tmp.write("\n")
                tmp.flush()
                config(candidate, allow_held=True)
                os.fchown(tmp.fileno(), stat.st_uid, stat.st_gid)
                os.fchmod(tmp.fileno(), stat.st_mode & 0o777)
                os.fsync(tmp.fileno())
                os.replace(candidate, path)
            finally:
                candidate.unlink(missing_ok=True)
    print("Saved. Balance timer changes take effect after restart.")


def select_mode():
    value = {"1": "Dry-Run", "2": "Normal"}.get(input("1 Dry-Run  2 Normal (activation held)  0 back: "))
    if value is None:
        return
    if json.loads(CONFIG.read_text()).get("mode") == value:
        print("Saved mode already selected.")
        return
    status = subprocess.run(["systemctl", "show", "-p", "ActiveState", "--value", UNIT],
                            capture_output=True, text=True, check=True)
    if status.stdout.strip() != "inactive":
        raise ValueError("stop the service before changing mode")
    with service_ownership(STATE):
        reconciled_history(CONFIG.with_name("journals.json"))
        edit(CONFIG, "mode", value, mode_change=True)
    print("Mode saved. Real Normal activation remains on hold.")


def history():
    data = paper_summary(STATE / "paper.sqlite3")
    daily = data["daily_utc"].values() if data else ()
    print("Hypothetical net since first session (USDT)", sum((r["pnl_usdt"] for r in daily), Decimal(0)))
    for worker, label in (("METIS", "METIS/m.USDT"), ("METIS/m.USDC", "METIS/m.USDC")):
        total = sum((row["workers"][worker]["pnl_usdt"] for row in daily if worker in row["workers"]), Decimal(0))
        print(label, "hypothetical net (USDT, stablecoins valued 1:1)", total)
    manifest = CONFIG.with_name("journals.json")
    path = json.loads(manifest.read_text())["kucoin"] if manifest.is_file() else None
    if not path:
        print("Actual P&L and unresolved operations unknown. No execution journal configured.")
        return
    with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        rows = db.execute("SELECT id,state,realized FROM arb_trades WHERE worker IN ('METIS','METIS/m.USDC')").fetchall()
    terminal = {"COMPLETE", "FIRST_FAILED", "ABORTED", "FAILED", "INCOMPLETE_FINAL"}
    exact = [Decimal(pnl) for _, state, pnl in rows if state in terminal and pnl is not None]
    print("Attributed actual net subtotal (USDT)", sum(exact, Decimal(0)))
    print("Unresolved operations", [key for key, state, _ in rows if state not in terminal])
    print("Terminal operations with unknown P&L", [key for key, state, pnl in rows if state in terminal and pnl is None])


def menu():
    worker = False
    while True:
        prompt = ("METIS: 1 start  2 stop  3 restart  4 status  5 config  6 mode  "
                  "7 console  8 arbitrage log  9 error log  10 profit  0 back" if worker else
                  "1 start bot  2 stop  3 restart  4 status  5 METIS  6 HBAR  0 exit")
        choice = input(prompt + "\n> ").strip()
        try:
            if choice in ACTIONS:
                subprocess.run(["systemctl", "--no-pager", ACTIONS[choice], UNIT], check=True)
            elif choice == "0":
                if not worker:
                    return
                worker = False
            elif not worker and choice == "5":
                worker = True
            elif not worker and choice == "6":
                print("HBAR disabled")
            elif worker and choice == "5":
                print(CONFIG.read_text())
                field = input("Setting (prefix usdc. for m.USDC, Enter or 0 to go back): ").strip()
                if field in {"", "0"}:
                    continue
                value = input("Value (Enter to cancel): ").strip()
                if value:
                    edit(CONFIG, field, value)
            elif worker and choice == "6":
                select_mode()
            elif worker and choice in {"7", "8", "9"}:
                name = {"7": "arbitrage_bot.log", "8": "trades.log", "9": "errors.log"}[choice]
                path = STATE / "logs/METIS" / name
                if choice == "8":
                    try:
                        empty = path.stat().st_size == 0
                    except FileNotFoundError:
                        empty = True
                    if empty:
                        print("No trades recorded yet.")
                        continue
                subprocess.run(["tail", "-n", "50", *(["-F"] if choice == "7" else []),
                                str(path)], check=True)
            elif worker and choice == "10":
                history()
        except KeyboardInterrupt:
            continue
        except (ValueError, OSError, sqlite3.Error, subprocess.CalledProcessError) as error:
            print("Operator action failed:", str(error) if isinstance(error, ValueError) else type(error).__name__)


if __name__ == "__main__":
    menu()
