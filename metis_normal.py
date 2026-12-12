"""Normal service composition. Real operation requires the separate owner grant."""
from dataclasses import replace
from hashlib import sha256
import json
from eth_utils import keccak
from web3 import HTTPProvider
from config import rpc_endpoint
from pathlib import Path
from threading import Thread
from time import time

from dex.netswap.client import NetSwap
from dex.netswap.config import CHAIN_ID, M_USDC, METIS, PAIR, USDC_PAIR
from kucoin.transport import Credentials
from dex.netswap.execution import NonceEvidence, Receipt, Fee, intent_hash
from dex.saucerswap.execution import Status
from dex.saucerswap.rpc import RpcError
from dex_execution import NetSwapExecution, MetisRecord
from execution_journal import ExecutionJournal
from execution_model import Policy
from kucoin.execution_adapter import KuCoinExecution
from kucoin.execution_transport import ClassicOrderPort
from network_read import read_budget
from logging_utils import MetisCycleLog
from trade_execution import ExecutionSession, TradeCoordinator


# Provisioned only by the service manager after independent owner authorization.
CREDENTIALS = Path("/run/credentials/metis-bot.service")
GRANT = CREDENTIALS / "normal-authorization.json"


def owner_granted(config_path, wallet, uid):
    try:
        grant = json.loads(GRANT.read_bytes())
        return (grant["mission"] == "METIS-OWNER-SIMPLIFY-001" and grant["authorize_normal"] is True
                and grant["chain"] == CHAIN_ID and grant["wallet"].lower() == wallet.lower()
                and grant["kucoin_uid"] == uid and grant["config_sha256"] == sha256(config_path.read_bytes()).hexdigest()
                and 0 < time() < int(grant["expires_unix"]))
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return False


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
        return Fee(units, price, 0, None, intent_hash(intent, wallet, nonce), quote.block_hash)

    def submit(self, packet):
        if not self.authorized():
            raise RpcError("Normal authorization revoked")
        result = self.writer.make_request("eth_chainId", [])
        if result.get("result") != hex(CHAIN_ID) or not self.authorized():
            raise RpcError("Metis submission network or authorization mismatch")
        result = self.writer.make_request("eth_sendRawTransaction", ["0x" + bytes(packet).hex()])
        identity = "0x" + keccak(packet).hex()
        if result.get("result") != identity:
            raise RpcError("Metis submission outcome unknown")
        return identity

    def receipt(self, identity, timeout):
        with read_budget(timeout):
            obs = self.dex.finalized_transaction(identity)
            if not obs:
                return None
            native = stable = 0
            side = None
            if obs.succeeded:
                row = self.dex.rpc("eth_getTransactionReceipt", identity)
                if row["transactionHash"] != identity or row["blockHash"] != obs.block_hash:
                    return None
                pair = USDC_PAIR if self.dex.stable_token == M_USDC else PAIR
                topic = "0x" + keccak(text="Swap(address,uint256,uint256,uint256,uint256,address)").hex()
                swaps = [log for log in row["logs"] if log["address"].lower() == pair
                         and log["topics"][:1] == [topic] and not log.get("removed")]
                if len(swaps) != 1:
                    return None
                data = swaps[0]["data"]
                if len(data) != 258 or not data.startswith("0x"):
                    return None
                a, b, c, d = (int(data[i:i+64], 16) for i in range(2, 258, 64))
                if not ((a and d and not (b or c)) or (b and c and not (a or d))):
                    return None
                native, stable = (a + c, b + d) if METIS < self.dex.stable_token else (b + d, a + c)
                side = "sell" if (a if METIS < self.dex.stable_token else b) else "buy"
            l1 = obs.separate_l1_fee or 0
            return MetisRecord(Receipt(identity, obs.nonce, obs.sender, obs.target,
                                       Status.SUCCESS if obs.succeeded else Status.FAILED, True, obs.network_fee),
                               native, stable, l1, obs.network_fee - l1, True, side)


class NormalWorker:
    def __init__(self, base, market, settings, session, uid, trades, stop):
        self.session, self.stop = session, stop
        self.logger = base.logger
        self.routes = {}
        writer = HTTPProvider(rpc_endpoint("metis"), request_kwargs={"timeout": 5}, exception_retry_configuration=None)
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
                                       lambda: (CREDENTIALS / "metis-signing-key").read_text().strip(), None)
            coordinator = TradeCoordinator(session, name, adapter, exchange, trades=trades)
            coordinator.stop_requested = stop.is_set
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
        for name, (worker, controls) in self.routes.items():
            if pending and name not in pending:
                continue
            policy = Policy(controls.amount, controls.profit_threshold, controls.max_loss,
                            0, controls.receipt_timeout,
                            tuple((k, str(v)) for k, v in vars(controls).items() if k != "usdc"))
            result = worker.cycle(policy, draining=draining or self.stop.is_set() or not controls.enabled,
                                  continue_trade=continue_trade, report=report)
            if result in {"COMPLETE", "INCOMPLETE"} and refresh:
                refresh()
            if result or worker.pending:
                return result
        return None


def serve_normal(config_path, settings, state, stop, ownership):
    from logging_utils import worker_logging
    from main_bot import _metis_worker, _market
    if not GRANT.is_file():
        raise ValueError("Normal on hold pending explicit owner authorization")
    log, trades = worker_logging("METIS", state / "logs", chain_id=1088)
    base, market = _metis_worker(log), _market(True)
    uid = (CREDENTIALS / "kucoin-uid").read_text().strip()
    market.rest.credentials = Credentials(**json.loads((CREDENTIALS / "kucoin-order").read_bytes()))
    market.settings = replace(market.settings, freshness=10, balance_interval=settings.balance_interval)
    config_digest = sha256(config_path.read_bytes()).digest()
    from metis_service import config, BalanceTimer
    if config(config_path, allow_held=True)[0] != settings:
        raise ValueError("Normal configuration changed during startup")
    def activation():
        return (owner_granted(config_path, base.wallet, uid)
                and sha256(config_path.read_bytes()).digest() == config_digest)
    journal = ExecutionJournal(json.loads(config_path.with_name("journals.json").read_text()))
    session = ExecutionSession(journal, ownership, activation, None)
    if not activation():
        raise ValueError("Normal on hold: activation evidence incomplete")
    worker = NormalWorker(base, market, settings, session, uid, trades, stop)
    timer = BalanceTimer()

    def read_balances(cancel):
        with read_budget(30, cancel):
            base.dex.connect()
            market.balances(refresh=True)
            for coordinator, controls in worker.routes.values():
                if controls.enabled or coordinator.pending:
                    coordinator.dex.available()

    thread = Thread(target=timer.run, args=(stop, lambda: read_balances(stop), settings.balance_interval,
                    settings.retry_interval, log, "Normal real balances unavailable; admission paused"))
    thread.start()
    try:
        while not stop.is_set():
            if sha256(config_path.read_bytes()).digest() != config_digest:
                updated, _ = config(config_path, allow_held=True)
                if (updated.mode != "Normal" or journal.open() or not owner_granted(config_path, base.wallet, uid)
                        or updated.balance_interval != settings.balance_interval):
                    log.warning("Normal configuration change held for stop, reconciliation and authorization")
                    break
                config_digest = sha256(config_path.read_bytes()).digest()
                if config(config_path, allow_held=True)[0] != updated:
                    raise ValueError("configuration changed during reload")
                settings = updated
                worker = NormalWorker(base, market, settings, session, uid, trades, stop)
                timer.request()
            admit = timer.ready()
            result = worker.tick(draining=not admit, continue_trade=admit, refresh=timer.request)
            if result:
                log.info("Normal coordinator outcome %s", result)
            stop.wait(settings.interval if timer.ready() else settings.retry_interval)
    finally:
        stop.set()
        timer.request()
        try:
            worker.tick(draining=True, continue_trade=False, refresh=lambda: read_balances(None))
        finally:
            thread.join()
