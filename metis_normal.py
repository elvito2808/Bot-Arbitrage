"""Normal service composition. Site evidence and a separate owner grant are mandatory."""
from dataclasses import replace
from hashlib import sha256
import json
from eth_utils import keccak
from web3 import HTTPProvider
from config import rpc_endpoint
from pathlib import Path
from threading import Event, Thread
from time import time

from dex.netswap.client import NetSwap
from dex.netswap.config import CHAIN_ID, M_USDC
from dex.netswap.execution import NonceEvidence, Receipt
from dex.saucerswap.execution import Status
from dex.saucerswap.rpc import RpcError
from dex_execution import NetSwapExecution, MetisRecord
from execution_journal import ExecutionJournal
from execution_model import Policy
from kucoin.execution_adapter import KuCoinExecution
from kucoin.execution_transport import ClassicOrderPort
from network_read import read_budget
from trade_execution import Activation, ExecutionSession, TradeCoordinator


# Provisioned only by the service manager after independent owner authorization.
GRANT = Path("/run/credentials/metis-bot.service/normal-authorization.json")


def owner_granted(config_path, wallet, uid):
    try:
        grant = json.loads(GRANT.read_bytes())
        return (grant["mission"] == "METIS-NORMAL-READY-001" and grant["authorize_normal"] is True
                and grant["chain"] == CHAIN_ID and grant["wallet"].lower() == wallet.lower()
                and grant["kucoin_uid"] == uid and grant["config_sha256"] == sha256(config_path.read_bytes()).hexdigest()
                and 0 < time() < int(grant["expires_unix"]))
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return False


class MetisPort:
    """Bind site evidence to the same nonce, quote block, transaction and finalized receipt."""
    def __init__(self, dex, site, authorized, writer):
        self.dex, self.site, self.authorized = dex, site, authorized
        self.writer = writer

    def nonce_evidence(self, wallet, quote):
        confirmed, pending = self.dex.observe_nonce(wallet, quote)
        return NonceEvidence(wallet, CHAIN_ID, quote.block_hash, confirmed, pending)

    def estimate(self, intent, wallet, nonce, quote):
        fee = self.site.enforced_fee(self.dex, intent, wallet, nonce, quote)
        if self.site.fee_enforceable(fee, intent, wallet, nonce, quote) is not True:
            raise RpcError("protocol-enforced fee evidence unavailable")
        return fee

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
            if not obs or obs.separate_l1_fee is None:
                return None
            deltas = self.site.attributed_principal(identity, obs.block_hash, self.dex.stable_token)
            if deltas is None:
                return None
            native, stable = deltas
            return MetisRecord(Receipt(identity, obs.nonce, obs.sender, obs.target,
                                       Status.SUCCESS if obs.succeeded else Status.FAILED, True, obs.network_fee),
                               native, stable, obs.separate_l1_fee, obs.network_fee - obs.separate_l1_fee, True)


class NormalWorker:
    def __init__(self, base, market, settings, session, site, trades, stop):
        self.session, self.site, self.stop = session, site, stop
        self.routes = {}
        writer = HTTPProvider(rpc_endpoint("metis"), request_kwargs={"timeout": 5}, exception_retry_configuration=None)
        order_port = ClassicOrderPort(market.settings, site.order_credentials, session.authorized)
        exchange = KuCoinExecution(market, order_port, site.uid, "METIS-USDT", site.account_fees,
                                   rate_reader=market.taker_rate)
        for name, token, controls in (("METIS", base.dex.stable_token, settings),
                                      ("METIS/m.USDC", M_USDC, settings.usdc)):
            pending = session.journal.trade(name)
            if not controls and not pending:
                continue
            controls = controls or replace(settings, enabled=False)
            dex = NetSwap(base.dex.rpc, base.dex.deployment, controls, stable_token=token, logger=base.logger)
            adapter = NetSwapExecution(dex, base.wallet, MetisPort(dex, site, session.authorized, writer),
                                       site.load_key, site.token_evidence, site.valuation, stable_value=site.stable_value)
            coordinator = TradeCoordinator(session, name, adapter, exchange, trades=trades, settlement=site.settlement)
            coordinator.stop_requested = stop.is_set
            self.routes[name] = coordinator, controls

    def tick(self, *, draining=False, continue_trade=True):
        pending = set(row["worker"] for row in self.session.journal.open())
        for name, (worker, controls) in self.routes.items():
            if pending and name not in pending:
                continue
            policy = Policy(controls.amount, controls.profit_threshold, controls.max_loss,
                            controls.second_leg_retries, controls.receipt_timeout,
                            tuple((k, str(v)) for k, v in vars(controls).items() if k != "usdc"))
            result = worker.cycle(policy, draining=draining or self.stop.is_set() or not controls.enabled,
                                  continue_trade=continue_trade)
            if worker.pending:
                return result
        return None


def serve_normal(config_path, settings, state, stop, ownership, *, site_factory=None):
    from main_bot import _market, _metis_worker
    from logging_utils import worker_logging
    if not GRANT.is_file():
        raise ValueError("Normal on hold: separate service-manager authorization missing")
    if site_factory is None:
        from metis_evidence import VerifiedSite
        site_factory = VerifiedSite
    log, trades = worker_logging("METIS", state / "logs", chain_id=1088)
    base, market = _metis_worker(log), _market(True)
    if base.dex.deployment is None or market.rest.credentials is None:
        raise ValueError("Normal on hold: pinned deployment and authenticated account required")
    market.settings = replace(market.settings, freshness=10, balance_interval=settings.balance_interval)
    site = site_factory(base.dex, base.wallet, market)
    config_digest = sha256(config_path.read_bytes()).digest()
    from metis_service import config
    if config(config_path, allow_held=True)[0] != settings:
        raise ValueError("Normal configuration changed during startup")
    def activation():
        evidence = site.activation()
        if (not isinstance(evidence, Activation) or not owner_granted(config_path, base.wallet, site.uid)
                or sha256(config_path.read_bytes()).digest() != config_digest):
            return Activation()
        return evidence
    journal = ExecutionJournal(json.loads(config_path.with_name("journals.json").read_text()))
    session = ExecutionSession(journal, ownership, activation, site.account_audit)
    if not activation().granted():
        raise ValueError("Normal on hold: activation evidence incomplete")
    worker = NormalWorker(base, market, settings, session, site, trades, stop)
    ready = Event()
    def refresh():
        while not stop.is_set():
            try:
                with read_budget(30, stop):
                    base.dex.connect()
                    market.balances(refresh=True)
                    for coordinator, controls in worker.routes.values():
                        if controls.enabled:
                            coordinator.dex.available()
                ready.set()
            except (ValueError, RuntimeError, OSError):
                ready.clear()
                log.error("Normal real balance observation unavailable")
            stop.wait(settings.balance_interval if ready.is_set() else settings.retry_interval)
    thread = Thread(target=refresh)
    thread.start()
    try:
        while not stop.is_set():
            if sha256(config_path.read_bytes()).digest() != config_digest:
                updated, _ = config(config_path, allow_held=True)
                if (updated.mode != "Normal" or journal.open() or not owner_granted(config_path, base.wallet, site.uid)
                        or updated.balance_interval != settings.balance_interval):
                    log.warning("Normal configuration change held for stop, reconciliation and authorization")
                    break
                config_digest = sha256(config_path.read_bytes()).digest()
                if config(config_path, allow_held=True)[0] != updated:
                    raise ValueError("configuration changed during reload")
                settings = updated
                worker = NormalWorker(base, market, settings, session, site, trades, stop)
                ready.clear()
            admit = ready.is_set()
            result = worker.tick(draining=not admit, continue_trade=admit)
            if result:
                log.info("Normal coordinator outcome %s", result)
            stop.wait(settings.interval if ready.is_set() else settings.retry_interval)
    finally:
        stop.set()
        try:
            worker.tick(draining=True, continue_trade=ready.is_set())
        finally:
            thread.join()
