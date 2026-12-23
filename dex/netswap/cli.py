"""NetSwap operator controls for the systemd-owned service."""
from contextlib import closing, contextmanager, nullcontext
from decimal import Decimal, localcontext
import fcntl
import json
import os
from pathlib import Path
import sqlite3
import subprocess
from tempfile import NamedTemporaryFile

from dotenv import dotenv_values
from dex.netswap.normal import ReadinessError, account_files, execution_history
from dex.netswap.service import config
from execution_journal import service_ownership
from lifecycle_lock import lifecycle_lock
from paper_trading import paper_summary

UNIT = "metis-bot.service"
INSTALLED_CONFIG = Path("/etc/metis-bot/service.json")
CONFIG = INSTALLED_CONFIG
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
        elif field in {"interval", "retry_interval", "balance_interval", "quote_validity", "liquidity_interval", "receipt_timeout",
               "gas_multiplier", "max_attempts", "slippage_bps", "deadline"}:
            value = int(value)
        elif field == "mode" and mode_change:
            if value not in {"Normal", "Dry-Run"}:
                raise ValueError("invalid mode")
        elif field not in {"amount", "profit_threshold", "max_loss", "fee_cap"}:
            raise ValueError("unsupported setting")
        target[field] = value
        stat = path.stat()
        with NamedTemporaryFile("w", dir=path.parent, delete=False) as tmp:
            candidate = Path(tmp.name)
            try:
                json.dump(raw, tmp, indent=2)
                tmp.write("\n")
                tmp.flush()
                config(candidate)
                os.fchown(tmp.fileno(), stat.st_uid, stat.st_gid)
                os.fchmod(tmp.fileno(), stat.st_mode & 0o777)
                os.fsync(tmp.fileno())
                os.replace(candidate, path)
            finally:
                candidate.unlink(missing_ok=True)
        fd = os.open(path.parent, os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    print("Saved.")


@contextmanager
def operator_lock():
    # Installed CLI, companion and dashboard contend on the same fixed inode.
    # Preserve the legacy local config lock for compatibility and fixtures.
    shared = lifecycle_lock() if CONFIG == INSTALLED_CONFIG else nullcontext()
    with shared, CONFIG.with_suffix(".operator.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def service_state():
    result = subprocess.run(["systemctl", "show", "-p", "ActiveState", "--value", UNIT],
                            capture_output=True, text=True, check=True)
    return result.stdout.strip()


def status_label():
    labels = {"active": "Running", "inactive": "Stopped", "failed": "Failed",
              "activating": "Starting", "deactivating": "Stopping"}
    return labels.get(service_state(), "Unknown")


def clean_stop():
    result = subprocess.run(["systemctl", "show", "-p", "Result", "--value", UNIT],
                            capture_output=True, text=True, check=True)
    return result.stdout.strip() == "success"


def control(action):
    subprocess.run(["systemctl", "--no-pager", action, UNIT], check=True)


def check_account():
    wallet = dotenv_values(CONFIG.with_name("readonly.env"), interpolate=False).get("METIS_ACCOUNT_ADDRESS")
    if not wallet:
        raise ReadinessError("Missing METIS_ACCOUNT_ADDRESS in readonly.env")
    account_files(CONFIG.with_name("credentials"), wallet)
    execution_history(CONFIG.with_name("journals.json"))


def check_transition(previous):
    manifest = CONFIG.with_name("journals.json")
    if manifest.exists() or previous == "Normal":
        pending = execution_history(manifest).open()
        if pending:
            raise ReadinessError(f"{len(pending)} pending or unknown trade(s). Mode unchanged. "
                                 "Start in Normal to reconcile existing identities.")


def select_mode():
    if CONFIG.with_name("installed").is_file():
        import owner_cli
        return owner_cli.select_mode()
    value = {"1": "Dry-Run", "2": "Normal"}.get(input(
        "EXECUTION MODE\n\n1. Dry-Run\n2. Normal\n0. Back\n> ").strip())
    if not value:
        return
    with operator_lock():
        previous = config(CONFIG)[0].mode
        if previous == value:
            print("Mode already selected.")
            return
        status = service_state()
        if status not in {"active", "inactive", "failed"}:
            raise ReadinessError("Service is transitioning. Mode unchanged.")
        running = status == "active"
        if running:
            if value == "Normal":
                check_account()
            else:
                # Detect inaccessible journals before interrupting a running recovery.
                execution_history(CONFIG.with_name("journals.json"))
            control("stop")
            if service_state() != "inactive" or not clean_stop():
                raise ReadinessError("Clean shutdown not confirmed. Mode unchanged.")
        # tmpfiles provisions the state directory even before first start.
        with service_ownership(STATE):
            check_transition(previous)
            edit(CONFIG, "mode", value, mode_change=True)
        if running:
            control("start")
            if service_state() != "active":
                raise ReadinessError(f"{value} saved. Service did not start. Check Error Log.")
        elif value == "Normal":
            try:
                check_account()
            except ReadinessError as error:
                print("Normal saved. Not ready to start:", error)
        print("NetSwap mode:", value)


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
        columns = {col[1] for col in db.execute("PRAGMA table_info(arb_trades)")}
        detail = "disposition" if "disposition" in columns else "NULL"
        rows = db.execute(f"SELECT id,state,realized,{detail} FROM arb_trades "
                          "WHERE worker IN ('METIS','METIS/m.USDC')").fetchall()
    terminal = {"COMPLETE", "FIRST_FAILED", "ABORTED", "FAILED", "INCOMPLETE_FINAL"}
    groups = {"exact": [], "fill_vwap": [], "unclassified": []}
    trades = []
    for identity, state, pnl, disposition in rows:
        trades.append((identity, state, pnl))
        if state not in terminal or pnl is None:
            continue
        # Older journals can contain amounts without method metadata.
        try:
            evidence = json.loads(disposition or "{}")
        except (ValueError, TypeError):
            evidence = {}
        quality = evidence.get("pnl_quality") if isinstance(evidence, dict) else None
        group = quality if quality in ("exact", "fill_vwap") else "unclassified"
        groups[group].append(Decimal(pnl))
    known = [value for amounts in groups.values() for value in amounts]
    with localcontext() as precision:
        precision.prec = 100
        print("Combined Normal results include any Fill VWAP calculations shown below.")
        print("Normal actual net subtotal (USDT)", sum(known, Decimal(0)) if known else "unknown")
        for key, label in (("exact", "Independent valuation"),
                           ("fill_vwap", "Calculated using matched KuCoin Fill VWAP for METIS gas (stablecoins 1:1)"),
                           ("unclassified", "Valuation method unavailable")):
            amounts = groups[key]
            print(label, "| trades", len(amounts), "| USDT", sum(amounts, Decimal(0)) if amounts else "n/a")
    print("Terminal trades with known P&L", len(known))
    print("Terminal trades with unknown P&L", sum(state in terminal and pnl is None for _, state, pnl in trades))
    print("Completed with unknown P&L", [key for key, state, pnl in trades if state == "COMPLETE" and pnl is None])
    print("Incomplete / open exposure", [key for key, state, _ in trades if state in {"INCOMPLETE", "INCOMPLETE_FINAL"}])
    print("Failed / aborted", [key for key, state, _ in trades if state in {"FAILED", "FIRST_FAILED", "ABORTED"}])
    print("Unresolved operations", [key for key, state, _ in trades if state not in terminal])
    print("Terminal operations with unknown P&L", [key for key, state, pnl in trades if state in terminal and pnl is None])


def action(command):
    if CONFIG.with_name("installed").is_file():
        import owner_cli
        return owner_cli.action(command)
    try:
        if command == "status":
            print("NetSwap Status:", status_label())
            return
        with operator_lock():
            if command in {"start", "restart"} and config(CONFIG)[0].mode == "Normal":
                check_account()
            control(command)
    except (ValueError, TypeError, OSError, sqlite3.Error, subprocess.CalledProcessError) as error:
        show_error(error)


def logs(choice):
    if choice not in ("7", "8", "9"):
        return
    name = {"7": "arbitrage_bot.log", "8": "trades.log", "9": "errors.log"}[choice]
    path = STATE / "logs/METIS" / name
    if choice == "8" and (not path.exists() or not path.stat().st_size):
        print("No trades recorded yet.")
        return
    prefix = ["runuser", "-u", "metis-bot", "--"] if CONFIG.with_name("installed").is_file() else []
    subprocess.run([*prefix, "tail", "-n", "50", *(["-F"] if choice == "7" else []),
                    str(path)], check=True)


def menu():
    while True:
        try:
            try:
                label = status_label()
            except (OSError, subprocess.CalledProcessError) as error:
                show_error(error)
                return
            try:
                mode = config(CONFIG)[0].mode
            except (OSError, ValueError, TypeError):
                mode = "Invalid or missing service.json"
            choice = input(
                f"NETSWAP\n\nStatus: {label}\nMode: {mode}\n\n"
                "1. Start\n2. Stop\n3. Restart\n4. Status\n5. Configuration\n6. Execution Mode\n"
                "7. Console\n8. Arbitrage Log\n9. Error Log\n10. Profit\n\n0. Back\n> "
            ).strip()
            if choice == "0":
                return
            if choice in ACTIONS:
                action(ACTIONS[choice])
            elif choice == "5":
                settings, _ = config(CONFIG)
                # Display validated fields only. Never dump a raw file to the console.
                print("Mode:", settings.mode)
                for label, route in (("METIS/m.USDT", settings), ("METIS/m.USDC", settings.usdc)):
                    if route:
                        print(label, "amount", route.amount, "profit_threshold", route.profit_threshold,
                              "enabled", route.enabled)
                for field in ("quote_validity", "liquidity_interval", "receipt_timeout", "gas_multiplier", "max_attempts"):
                    print(field, getattr(settings, field))
                print("interval", settings.interval, "retry_interval", settings.retry_interval,
                      "balance_interval", settings.balance_interval, "max_loss", settings.max_loss)
                print("slippage_bps", settings.slippage_bps, "(1 = 0.01%)",
                      "deadline", settings.deadline, "(seconds)", "fee_cap", settings.fee_cap, "(METIS, L2)")
                field = input("Setting (prefix usdc. for m.USDC, Enter or 0 to go back): ").strip()
                if field in {"", "0"}:
                    continue
                value = input("Value (Enter to cancel): ").strip()
                if value:
                    with operator_lock():
                        edit(CONFIG, field, value)
            elif choice == "6":
                select_mode()
            elif choice in {"7", "8", "9"}:
                logs(choice)
            elif choice == "10":
                history()
        except KeyboardInterrupt:
            continue
        except (ValueError, TypeError, OSError, sqlite3.Error, subprocess.CalledProcessError) as error:
            show_error(error)


def show_error(error):
    if isinstance(error, ReadinessError):
        print(error)
    elif isinstance(error, BlockingIOError):
        print("Service state directory is still locked.")
    elif isinstance(error, subprocess.CalledProcessError):
        print("System command failed. Exit code", error.returncode)
    elif isinstance(error, OSError):
        print("Check file permissions and installation. OS error", error.errno)
    elif isinstance(error, sqlite3.Error):
        print("Cannot read the trading history database.")
    else:
        print("Invalid configuration. Check the setting, amount, interval and enabled flags.")
