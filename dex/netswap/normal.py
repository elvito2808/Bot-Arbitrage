"""Normal service composition. Single NetSwap mode, live ownership and durable recovery."""
import notify_events as notify
import finance_publish as finance
import telemetry_writer as telemetry
from dataclasses import replace
import os
import re
import sqlite3
from eth_account import Account
import json
from eth_utils import keccak
from web3 import HTTPProvider
from web3.exceptions import Web3Exception
from eth_abi.exceptions import DecodingError
from dex.netswap.config import metis_endpoint
from pathlib import Path
from time import monotonic, sleep
from threading import Event, Thread, Lock
from balance_manager import startup_admitted
from .service import BalanceTimer, config, diagnostic, initialize, monitor_liquidity

from dex.netswap.client import NetSwap, contract
from dex.netswap.config import CHAIN_ID, M_USDC, METIS
from kucoin.transport import Credentials
from dex.netswap.execution import NonceEvidence, Receipt, Fee, intent_hash
from execution_model import Status
from rpc import RpcError
from dex.netswap.adapter import NetSwapExecution, MetisRecord
from dex.netswap.journal import NetSwapJournal
from execution_model import Policy
from kucoin.execution import KuCoinExecution
from kucoin.execution_transport import ClassicOrderPort
from network_read import read_budget
from logging_utils import MetisCycleLog
from trade_execution import ExecutionSession, TradeCoordinator


class ReadinessError(ValueError):
    """Fixed operator-facing diagnostics. Never include a credential or provider response."""


def account_files(directory, wallet, prefix=""):
    def read(name):
        try:
            value = (directory / (prefix + name)).read_text().strip()
        except (OSError, UnicodeError):
            raise ReadinessError(f"Missing or unreadable {name}") from None
        if not value:
            raise ReadinessError(f"Empty {name}")
        return value

    if (directory / (prefix + "profile")).is_file():
        from service_setup import account
        try:
            derived, uid, credentials, key = account(json.loads(read("profile")))
        except (ValueError, TypeError):
            raise ReadinessError("Invalid trading credential profile") from None
        if derived.lower() != wallet.lower():
            raise ReadinessError("Metis signing key does not match wallet")
        return uid, credentials, key

    uid = read("kucoin-uid")
    if not re.fullmatch(r"[1-9][0-9]*", uid):
        raise ReadinessError("Invalid KuCoin account UID")
    try:
        credentials = Credentials(**json.loads(read("kucoin-order")))
        if credentials.version != "3":
            raise ValueError
    except ReadinessError:
        raise
    except (ValueError, TypeError):
        raise ReadinessError("Invalid KuCoin Classic v3 trading credentials") from None
    key = read("metis-signing-key")
    try:
        matches = Account.from_key(key).address.lower() == wallet.lower()
    except Exception:
        raise ReadinessError("Invalid Metis signing key or wallet address") from None
    if not matches:
        raise ReadinessError("Metis signing key does not match METIS_ACCOUNT_ADDRESS")
    return uid, credentials, key


def execution_history(manifest, *, read_only=True):
    try:
        paths = json.loads(manifest.read_text())
        if not isinstance(paths, dict) or set(paths) != set(NetSwapJournal.LEGACY):
            raise ReadinessError("journals.json must specify netswap and kucoin")
        for venue, path in paths.items():
            if not isinstance(path, str) or not Path(path).is_absolute() or not Path(path).is_file():
                raise ReadinessError(f"Missing or invalid {venue} journal path")
        journal = NetSwapJournal(paths, read_only=read_only)
        if not startup_admitted(journal.inspect):
            raise ReadinessError("Unlinked venue history or invalid execution journal schema")
        if not journal.settlement_history_complete():
            raise ReadinessError("Incomplete settlement history")
        if any(row["worker"] not in {"METIS", "METIS/m.USDC"} for row in journal.open()):
            raise ReadinessError("Unrecognized pending route in execution journal")
        return journal
    except ReadinessError:
        raise
    except FileNotFoundError:
        raise ReadinessError("Missing journals.json or execution database") from None
    except (OSError, sqlite3.Error, ValueError, TypeError, KeyError):
        raise ReadinessError("Invalid journals.json or unreadable execution history") from None


class MetisPort:
    """Read gas fields and finalized pair events directly from Metis."""
    def __init__(self, dex, authorized, writer):
        self.dex, self.authorized = dex, authorized
        self.writer = writer

    def nonce_evidence(self, wallet, quote):
        confirmed, pending = self.dex.observe_nonce(wallet, quote)
        return NonceEvidence(wallet, CHAIN_ID, quote.block_hash, confirmed, pending)

    def estimate(self, intent, wallet, nonce, quote):
        units, price = self.dex.diagnostic_gas(intent, quote, wallet)
        # Reserve transaction gas only. No independent L1 guarantee is assumed.
        return Fee(units, price * self.dex.settings.gas_multiplier, 0, None, intent_hash(intent, wallet, nonce), quote.block_hash)

    def submit(self, packet):
        if not self.authorized():
            raise RpcError("Normal stopped or runtime checks failed")
        result = self.writer.make_request("eth_chainId", [])
        if result.get("result") != hex(CHAIN_ID) or not self.authorized():
            raise RpcError("Metis submission network or service mode mismatch")
        result = self.writer.make_request("eth_sendRawTransaction", ["0x" + bytes(packet).hex()])
        identity = "0x" + keccak(packet).hex()
        if result.get("result") != identity:
            raise RpcError("Metis submission outcome unknown")
        return identity

    def receipt(self, identity, timeout):
        with read_budget(timeout):
            deadline = monotonic() + timeout
            while True:
                obs = self.dex.finalized_transaction(identity)
                if obs:
                    break
                remaining = deadline - monotonic()
                if remaining <= 0:
                    return None
                sleep(min(0.5, remaining))
                if monotonic() >= deadline:
                    return None
            native = stable = 0
            side = None
            if obs.succeeded:
                pair = self.dex.pair
                event = contract("pair", pair).events.Swap()
                swaps = [log for log in obs.logs if log["address"].lower() == pair
                         and log["topics"][:1] == [event.topic] and not log.get("removed")]
                if len(swaps) != 1:
                    return None
                try:
                    amounts = event.process_log(swaps[0])["args"]
                except (Web3Exception, DecodingError, ValueError, TypeError, KeyError):
                    return None
                a, b = amounts["amount0In"], amounts["amount1In"]
                c, d = amounts["amount0Out"], amounts["amount1Out"]
                if not ((a and d and not (b or c)) or (b and c and not (a or d))):
                    return None
                native, stable = (a + c, b + d) if METIS < self.dex.stable_token else (b + d, a + c)
                side = "sell" if (a if METIS < self.dex.stable_token else b) else "buy"
            l1 = obs.separate_l1_fee or 0
            return MetisRecord(Receipt(identity, obs.nonce, obs.sender, obs.target,
                                       Status.SUCCESS if obs.succeeded else Status.FAILED, True, obs.network_fee),
                               native, stable, l1, obs.network_fee - l1, True, side)


class NormalWorker:
    def __init__(self, base, market, settings, session, uid, trades, stop, *, signing_key=None):
        if settings.mode != "Normal":
            raise ReadinessError("Normal worker cannot use Dry-Run settings")

        def load_key():
            if stop.is_set() or not session.authorized() or not signing_key:
                raise RpcError("Normal stopped or signing key unavailable")
            return signing_key

        def report_failure(stage, error):
            base.logger.error("%s", diagnostic(f"Normal {stage}", error))

        self.session, self.stop = session, stop
        self.logger = base.logger
        self.routes = {}
        writer = HTTPProvider(metis_endpoint(), request_kwargs={"timeout": 5}, exception_retry_configuration=None)
        order_port = ClassicOrderPort(market.settings, market.rest.credentials, session.authorized)
        exchange = KuCoinExecution(market, order_port, uid, "METIS-USDT", None)
        for name, token, controls in (("METIS", base.dex.stable_token, settings),
                                      ("METIS/m.USDC", M_USDC, settings.usdc)):
            pending = session.journal.trade(name)
            if not controls and not pending:
                continue
            controls = controls or replace(settings, enabled=False)
            dex = NetSwap(base.dex.rpc, base.dex.deployment, controls, stable_token=token, logger=base.logger)
            adapter = NetSwapExecution(dex, base.wallet, MetisPort(dex, session.authorized, writer),
                                       load_key, None)
            coordinator = TradeCoordinator(session, name, adapter, exchange, trades=trades)
            coordinator.stop_requested = stop.is_set
            coordinator.report_failure = report_failure
            self.routes[name] = coordinator, controls

    def tick(self, *, draining=False, continue_trade=True, refresh=None):
        pending = set(row["worker"] for row in self.session.journal.open())
        report = None
        if not pending and not draining and not self.stop.is_set() and getattr(self, "logger", None):
            sizes = {("m.USDT" if name == "METIS" else "m.USDC"): controls.amount
                     for name, (_, controls) in self.routes.items() if controls.enabled}
            report = MetisCycleLog(self.logger, sizes)
        try:
            return self._tick(pending, draining, continue_trade, refresh, report)
        finally:
            if report is not None:
                report.finish()

    def _tick(self, pending, draining, continue_trade, refresh, report):
        finance.clear()
        frame = {}
        for name, (worker, controls) in self.routes.items():
            if pending and name not in pending:
                continue
            policy = Policy(controls.amount, controls.profit_threshold, controls.max_loss,
                            0, controls.receipt_timeout,
                            tuple((k, str(v)) for k, v in vars(controls).items() if k != "usdc"))
            result = worker.cycle(policy, draining=draining or self.stop.is_set() or not controls.enabled,
                                  continue_trade=continue_trade, report=report, frame=frame)
            if notify.enabled():
                if result in ("UNKNOWN", "BLOCKED", "INCOMPLETE"):
                    try:
                        notify.outcome(self.session.journal.trade(name), "UNKNOWN")
                        notify.emit("ok", key="Journal observation")
                    except Exception:
                        notify.emit("error", key="Journal observation", critical=True)
                if result in ("UNKNOWN", "BLOCKED", "INCOMPLETE", "FAILED", "COMPLETE"):
                    notify.emit("error" if result in ("UNKNOWN", "BLOCKED", "INCOMPLETE", "FAILED")
                                else "ok", key="Execution " + name, critical=True)
            waiting = isinstance(worker.followup, tuple)
            if refresh and not waiting and result in {"COMPLETE", "INCOMPLETE", "FAILED", "UNKNOWN"}:
                refresh()
            if result or worker.pending:
                return result
        return None


def serve_normal(config_path, settings, state, stop, ownership, build_worker, build_market):
    from logging_utils import worker_logging
    if settings.mode != "Normal" or ownership() is not True:
        raise ReadinessError("Normal requires a running service with the shared lock")
    log, trades = worker_logging("METIS", state / "logs", level=settings.log_level, chain_id=CHAIN_ID)
    try:
        base = build_worker(log)
    except (ValueError, OSError, TypeError):
        message = "Check METIS_ACCOUNT_ADDRESS, RPC and deployment settings"
        log.error("Normal startup failed: %s", message)
        raise ReadinessError(message) from None
    directory = Path(os.environ.get("CREDENTIALS_DIRECTORY", "/run/credentials/metis-bot.service"))
    try:
        uid, credentials, key = account_files(directory, base.wallet, "account_")
        journal = execution_history(config_path.with_name("journals.json"), read_only=False)
        if os.getenv("METIS_MANAGED"):
            from service_setup import check_recovery, verify_exchange, SetupError
            try:
                check_recovery(journal, base.wallet, uid)
                verify_exchange(uid, credentials)
                from telemetry_writer import send
                send("permissions","verified")
            except SetupError as error:
                from telemetry_writer import send
                send("permissions","failed")
                raise ReadinessError(str(error)) from None
    except ReadinessError as error:
        log.error("Normal startup failed: %s", error)
        raise
    notify.emit("ok", key="Service startup")
    market = build_market(False)
    market.rest.credentials = credentials

    def current_mode():
        if stop.is_set() or cancel.is_set() or not timer.ready():
            return None
        current, _ = config(config_path)
        return current.mode if current == settings else None

    session = ExecutionSession(journal, ownership, current_mode)
    while not stop.is_set():
        timer = BalanceTimer()
        from dex.netswap.service import apply_market_settings
        apply_market_settings(market, settings)
        log.setLevel(settings.log_level)
        worker = NormalWorker(base, market, settings, session, uid, trades, stop, signing_key=key)
        from telemetry_writer import net_config
        net_config(settings)
        telemetry.net_config(settings)
        cancel = Event()
        lock = Lock()
        routes = [coordinator.dex.dex for coordinator, _ in worker.routes.values()]
        if not initialize(routes, stop, log) and not journal.open():
            return

        def read_balances(*, final=False):
            with lock, read_budget(10 if final else 30, None if final else cancel):
                finance.clear_balance()
                balances = notify.observed("KuCoin", market.balances, refresh=True)
                values = {}
                for coordinator, controls in worker.routes.values():
                    if (controls.enabled and not coordinator.dex.dex.invalid) or coordinator.pending:
                        snapshot = notify.observed("Metis", coordinator.dex.available)
                        values.update(snapshot)
                finance.real_balance(values,balances,settings.balance_interval,
                    max((controls.reserve for _,controls in worker.routes.values() if controls.enabled),default=None))
                if notify.enabled():
                    public = notify.real(values)
                    public.update({"KUCOIN/" + k: str(v.available) for k, v in balances.items()
                                   if k in ("METIS", "USDT") and not v.held})
                    notify.emit("balance", values=public)
                log.info("Balances updated (Normal real accounts)")

        thread = Thread(target=timer.run, args=(cancel, read_balances, settings.balance_interval,
                        settings.retry_interval, log, "Normal balance refresh"))
        liquidity = Thread(target=monitor_liquidity, args=(lambda: routes, cancel,
                           settings.liquidity_interval, log, lock))
        liquidity.start()
        thread.start()
        try:
            while not stop.is_set():
                try:
                    updated, _ = config(config_path)
                    notify.emit("ok", key="Configuration reload")
                except (OSError, ValueError, TypeError) as error:
                    notify.emit("error", key="Configuration reload")
                    log.error("%s", diagnostic("Configuration reload", error))
                    updated = None
                if updated is not None and updated.mode != "Normal":
                    stop.set()
                    break
                if updated and updated != settings and not journal.open():
                    settings = updated
                    notify.configure(updated)
                    break
                draining = notify.drain(stop, blocked=True)
                if draining and not journal.open():
                    notify.drain(stop)
                if stop.is_set():
                    break
                admit = timer.ready() and updated == settings
                with lock:
                    if any(dex.disconnected for dex in routes) and not journal.open():
                        if not initialize(routes, stop, log, reconnect=True):
                            break
                    result = worker.tick(draining=draining or not admit, continue_trade=admit, refresh=timer.request)
                    if any(c.followup for c, _ in worker.routes.values()):
                        result = worker.tick(draining=stop.is_set(), refresh=timer.request)
                notify.emit("ok", key="Service failure")
                if result:
                    emit = log.error if result in {"UNKNOWN", "BLOCKED", "INCOMPLETE", "FAILED"} else log.info
                    emit("Normal coordinator outcome %s", result)
                stop.wait(settings.interval if admit else settings.retry_interval)
        finally:
            cancel.set()
            timer.request()
            thread.join()
            liquidity.join()
            if stop.is_set() and journal.open():
                result = worker.tick(draining=True, continue_trade=False, refresh=lambda: read_balances(final=True))
                log.warning("Shutdown reconciliation %s", result)
