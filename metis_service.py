"""METIS service. Select the launch path from validated NetSwap settings."""
import notify_events as notify
import telemetry_writer as telemetry
import argparse
import os
from dataclasses import replace
import json
from pathlib import Path
import signal
import sqlite3
from threading import Event, Thread

from rpc import RpcError
from execution_journal import execution_ownership, service_ownership
from dex.netswap.journal import NetSwapJournal
from dex.netswap.normal import ReadinessError, serve_normal
from balance_manager import startup_admitted
from kucoin.transport import Unavailable
from logging_utils import worker_logging
from main_bot import _metis_worker, _market
from network_read import read_budget
from paper_trading import PaperLedger, read_balances

from dex.netswap.service import BalanceTimer as BalanceTimer, ServiceSettings as ServiceSettings
from dex.netswap.service import MissionWorker, config, diagnostic, initialize, monitor_liquidity, apply_market_settings


def reconciled_history(manifest):
    journal = NetSwapJournal(json.loads(manifest.read_text()), read_only=True)
    if not startup_admitted(journal.inspect) or journal.open() or not journal.settlement_history_complete():
        raise ValueError("unresolved or unverified execution history")
    return journal


def serve(settings_path, state, stop, *, ownership=lambda: False):
    settings, retry = config(settings_path)
    managed = bool(os.getenv("METIS_MANAGED"))
    if managed:
        from shared_control import selected, paper_bound, journal_binding
        if selected():
            from shared_service import serve as serve_shared
            return serve_shared(settings_path,state,settings,stop,ownership)
        if paper_bound(state) or journal_binding(state)[0] is not None:
            raise ReadinessError("Shared history cannot be opened in legacy mode")
        from service_setup import account, running
        if settings_path.with_name("approved-mode").read_text().strip() != settings.mode:
            raise ReadinessError("Explicit CLI Start required for this mode")
        if settings.mode == "Normal":
            profile = Path(os.environ["CREDENTIALS_DIRECTORY"]) / "account_profile"
            if not profile.is_file():
                raise ReadinessError("Missing managed trading profile. Use the local CLI.")
            os.environ["METIS_ACCOUNT_ADDRESS"] = account(json.loads(profile.read_text()))[0]
        else:
            # Syntactic recipient for simulated calldata only. No account reads or signer.
            os.environ["METIS_ACCOUNT_ADDRESS"] = "0x" + "0" * 40
        running(state, True)
    if not managed:
        from shared_control import paper_bound, journal_binding
        if paper_bound(state) or journal_binding(state)[0] is not None:
            raise ReadinessError("Shared history requires the managed coordinator")
    notify.configure(settings)
    if settings.mode == "Normal":
        if ownership() is not True:
            raise ValueError("execution lock not held")
        return serve_normal(settings_path, settings, state, stop, ownership, _metis_worker, _market)
    manifest = settings_path.with_name("journals.json")
    if manifest.exists():
        reconciled_history(manifest)
    log, trades = worker_logging("METIS", state / "logs", level=settings.log_level, chain_id=1088)
    base = _metis_worker(log)
    market = _market(False)
    base.dex.settings = settings
    apply_market_settings(market, settings)
    ledger = PaperLedger(state / "paper.sqlite3", read_balances(settings_path.with_name("balances.json")),
                         new_session=True)
    worker = MissionWorker(base.dex, base.wallet, market, ledger, trades, log)
    telemetry.net_config(settings)
    if not initialize(worker.routes.values(), stop, log):
        return
    notify.emit("ok", key="Service startup")
    # Diagnostic RPC has its own single-flight transport, independent of price reads.
    if not managed:
        diagnostic_dex, diagnostic_market = _metis_worker(log).dex, _market(True)

    def observe():
        with worker.cycle_lock, read_budget(5, stop):
            if managed:
                worker.refresh()
                return
            worker.diagnose(diagnostic_dex, diagnostic_market)
            if worker.observed[1] is None:
                raise Unavailable("KuCoin read-only balance credentials required")

    thread = Thread(target=worker.timer.run, args=(stop, observe, settings.balance_interval, retry,
                    log, "Initial or periodic wallet and KuCoin balance refresh"),
                    kwargs={"timing": lambda: worker.dex.settings})
    liquidity = Thread(target=monitor_liquidity, args=(lambda: worker.routes.values(), stop,
                       lambda: worker.dex.settings.liquidity_interval, log, worker.cycle_lock))
    liquidity.start()
    thread.start()
    try:
        while not stop.is_set():
            if notify.drain(stop):
                break
            delay = retry
            stage = "Configuration reload: check service.json"
            try:
                updated, retry = config(settings_path)
                notify.emit("ok", key="Configuration reload")
                if updated.mode != "Dry-Run":
                    notify.emit("error", key="Unexpected mode", critical=True)
                    log.error("Mode changed outside CLI. Stopping read-only worker.")
                    break
                notify.emit("ok", key="Unexpected mode")
                if updated != worker.dex.settings:
                    worker.configure(updated)
                    notify.configure(updated)
                    apply_market_settings(market, updated)
                    telemetry.net_config(updated)
                    log.setLevel(updated.log_level)
                    with worker.cycle_lock:
                        if not initialize(worker.routes.values(), stop, log):
                            break
                    worker.timer.request()
                if any(route.disconnected for route in worker.routes.values()):
                    with worker.cycle_lock:
                        if not initialize(worker.routes.values(), stop, log, reconnect=True):
                            break
                if not worker.timer.ready():
                    stop.wait(retry)
                    continue
                stage = "Paper balance frame: check SQLite inventory"
                if worker.frame is None:
                    worker.refresh()
                notify.emit("ok", key="Paper balance frame")
                stage = "Quote cycle"
                with read_budget(30, stop):
                    worker.assess(stop)
                notify.emit("ok", key="Quote cycle")
                notify.emit("ok", key="Service failure")
                delay = updated.interval
            except (ValueError, OSError, RpcError, Unavailable, sqlite3.Error, KeyError, TypeError) as error:
                notify.emit("error", key=stage.split(":")[0])
                worker.snapshots.clear()
                if isinstance(error, sqlite3.Error):
                    stage = "Paper balance frame: check SQLite permissions"
                log.error("%s; retry in %ss", diagnostic(stage, error), retry)
            stop.wait(delay)
    finally:
        stop.set()
        worker.timer.request()
        thread.join()
        liquidity.join()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=Path("/etc/metis-bot/service.json"))
    parser.add_argument("--state", type=Path, default=Path("/var/lib/metis-bot"))
    options = parser.parse_args()
    stop = Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    stage = "State directory or shared host lock: check tmpfiles and service group"
    try:
        with service_ownership(options.state), execution_ownership() as ownership:
            stage = "Service startup: check mode, account, configuration and journal permissions"
            telemetry.start(options.state,"metis_netswap")
            try:
                serve(options.config, options.state, stop, ownership=ownership)
            except ReadinessError:
                telemetry.log("startup_failed")
                raise
            except Exception:
                telemetry.log("service_failed")
                raise
            finally:
                telemetry.stop()
    except ReadinessError as error:
        notify.emit("error", key="Service startup", critical=True)
        # Only fixed messages from account and journal validation reach the console.
        raise SystemExit(str(error)) from None
    except (ValueError, RuntimeError, OSError, ArithmeticError, KeyError, TypeError, sqlite3.Error) as error:
        notify.emit("error", key="Service failure", critical=True)
        raise SystemExit(diagnostic(stage, error)) from None
    finally:
        telemetry.stop()
        notify.shutdown()


if __name__ == "__main__":
    main()
