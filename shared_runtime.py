"""Composition root for both workers; deployment/CLI activation belongs to QS05.

Only explicit, qualified inputs construct Normal mode. No environment secret
loading, default real writer, automatic service startup or mode transition.
"""
from dataclasses import dataclass
from threading import Thread
from decimal import Decimal
from time import monotonic
from dex.netswap.config import M_USDT, STABLE_SCALE, NATIVE_SCALE
from dex.quickswap.paper import paper_leg as polygon_paper_leg
from arbitrage import Evidence, Leg, ZERO
from paper_trading import PaperLedger
from rpc import RpcError
from shared_workers import paper_inventory

from dex.netswap.adapter import NetSwapExecution
from dex.netswap.normal import MetisPort
from dex.quickswap.adapter import QuickSwapExecution
from dex.quickswap.execution import PolygonWriter
from kucoin.cached_execution import CachedKuCoinExecution
from kucoin.execution_transport import ClassicOrderPort
from main_bot import run_workers
from shared_execution import Route, shared_ownership
from shared_journal import SharedJournal, ROUTES
from shared_workers import NormalWorker, PaperWorker


@dataclass(frozen=True)
class NormalSpec:
    name:str
    dex:object
    wallet:str
    provider:object
    key_loader:object
    request:object
    policy:object
    settings:object
    fees:object=None
    valuation:object=None
    token_evidence:object=None
    enabled:bool=True
    active:object=lambda:True
    retry_interval:int=5
    read_budget:int=30
    token_current:object=None
    owner_fixed:bool=False
    admit:object=lambda:True


def verify_account(manager, account_client, credentials, uid):
    if (account_client is manager.client or account_client.rest.credentials is not credentials
            or getattr(manager.client.rest,"credentials",None) is not None):
        raise ValueError("dedicated shared account client and separate public producer required")
    # Verify the authenticated account itself, not just a caller-supplied UID.
    info=account_client.rest.request("identity")
    if (str(info["uid"])!=uid or "spot" not in
            {s.strip().lower() for s in info["permission"].split(",")}):
        raise ValueError("shared authenticated KuCoin UID or Spot permission mismatch")


def metis_observe(dex):
    """Retry connectivity and zero liquidity at each independent worker cycle."""
    if getattr(dex,"disconnected",False) is True:
        dex.connect()
    if getattr(dex,"liquid",None) is False:
        dex.liquidity()
    return dex.quote()


def bind_normal(coordinator, manager, account_client, credentials, specs, stop):
    """All routes use one private account client; independent public price producer."""
    verify_account(manager,account_client,credentials,coordinator.journal.account)
    if not {"METIS","ORBS/USDC.e"}<={s.name for s in specs} or len({s.name for s in specs})!=len(specs):
        raise ValueError("both independent Worker routes required")
    requests={r.key for r in manager.requests}
    routes=[]
    for spec in specs:
        if (spec.name not in ROUTES or spec.request.key not in requests or
                spec.request.symbol!=ROUTES[spec.name][1] or spec.request.amount!=spec.policy.amount
                or spec.policy.timeout!=spec.settings.receipt_timeout
                or (spec.name=="ORBS/USDC.e" and spec.request.amount!=Decimal(10000))):
            raise ValueError("missing exact configured cached price request")
        name=spec.name
        if name.startswith("METIS") and (spec.dex.settings!=spec.settings or
                (spec.dex.stable_token==M_USDT)!=(name=="METIS") or spec.settings.amount!=spec.policy.amount):
            raise ValueError("NetSwap route settings do not match admission")
        send=lambda name=name: not stop.is_set() and coordinator.may_send(name)
        sign=lambda name=name: not stop.is_set() and coordinator.may_sign(name)
        def key(spec=spec,sign=sign):
            if not sign():
                raise RuntimeError("shared signing disarmed")
            return spec.key_loader()
        order=ClassicOrderPort(account_client.settings,credentials,send,symbols={spec.request.symbol},
                               quotas=getattr(account_client.rest,"quotas",None))
        market=CachedKuCoinExecution(account_client,order,coordinator.journal.account,spec.request,manager.cache,
                                     fees=spec.fees,validity=manager.validity,owner_fixed=spec.owner_fixed)
        if name=="ORBS/USDC.e":
            writer=PolygonWriter(spec.provider,send,spec.wallet)
            dex=QuickSwapExecution(spec.dex,spec.wallet,spec.settings,writer,key,spec.valuation,
                                   spec.token_evidence,sign,send,token_current=spec.token_current,owner_fixed=spec.owner_fixed)
            attempts,retry,interval=spec.settings.max_attempts,spec.settings.retry,spec.settings.cycle_interval
        else:
            dex=NetSwapExecution(spec.dex,spec.wallet,MetisPort(spec.dex,send,spec.provider),key,None)
            dex.observe=lambda frame=None,spec=spec:metis_observe(spec.dex)
            attempts,retry,interval=spec.settings.max_attempts,spec.retry_interval,spec.settings.interval
        route=Route(name,dex,market,spec.policy,attempts,retry,interval,spec.enabled,
                    lambda spec=spec: not stop.is_set() and spec.active() is True,
                    spec.settings.balance_interval,spec.settings.liquidity_interval,spec.admit)
        coordinator.add(route)
        routes.append(route)
    # No orphan route may be silently left behind on restart.
    if any(row["worker"] not in {r.name for r in routes} for row in coordinator.journal.open()):
        raise RuntimeError("pending journal route missing from runtime")
    workers=tuple(NormalWorker(r,coordinator) for r in routes)
    for worker,spec in zip(workers,specs):worker.read_seconds=spec.read_budget
    return workers


def run_normal(paths,uid,manager,account_client,credentials,specs,read_mode,stop):
    if read_mode()!="Normal":
        raise RuntimeError("explicit Normal authorization required")
    def journal_factory(held):
        verify_account(manager,account_client,credentials,uid)
        return SharedJournal(paths,uid,held)
    with shared_ownership(journal_factory,read_mode) as coordinator:
        workers=bind_normal(coordinator,manager,account_client,credentials,tuple(specs),stop)
        feed=Thread(target=manager.run,args=(stop,),daemon=True)
        return run_workers(workers,stop,auxiliaries=(feed,),shutdown_timeout=None)


def run_dry_run(manager,workers,stop):
    workers=tuple(workers)
    if (not workers or any(not isinstance(w,PaperWorker) or w.cache is not manager.cache for w in workers)
            or not {"METIS","ORBS/USDC.e"}<={w.name for w in workers}
            or len({id(w.ledger) for w in workers})!=1
            or any(w.ledger.reset_on_shortfall for w in workers)
            or any(w.request.key not in {r.key for r in manager.requests} for w in workers)):
        raise ValueError("both paper Workers require one shared inventory and price manager")
    return run_workers(workers,stop,auxiliaries=(Thread(target=manager.run,args=(stop,),daemon=True),))


@dataclass(frozen=True)
class PaperSpec:
    name:str
    dex:object
    request:object
    settings:object
    threshold:Decimal
    valuation:object=None
    enabled:object=lambda:True
    retry_interval:int=5
    read_budget:int=30
    owner_fixed:bool=False


def bind_dry_run(manager, specs, path, initial):
    """Build both paper routes without constructing any key, writer, or private account."""
    specs=tuple(specs)
    if (len({s.name for s in specs})!=len(specs) or not {"METIS","ORBS/USDC.e"}<={s.name for s in specs}
            or getattr(manager.client.rest,"credentials",None) is not None):
        raise ValueError("public-only both-route paper runtime required")
    ledger=PaperLedger(path,paper_inventory(initial),reset_on_shortfall=False)
    paper_inventory(ledger.inventory())  # do not silently reset or upgrade a legacy inventory
    workers=[]
    for spec in specs:
        if (spec.name not in ROUTES or spec.request.symbol!=ROUTES[spec.name][1]
                or spec.request.key not in {r.key for r in manager.requests}):
            raise ValueError("paper route has no matching price request")
        if spec.name=="ORBS/USDC.e":
            if not spec.owner_fixed and not callable(spec.valuation):
                raise ValueError("explicit paper cost policy required")
            def leg(q,side,spec=spec):
                value=None if spec.owner_fixed else spec.valuation(q)
                return polygon_paper_leg(spec.dex,spec.settings,value,q,side,clock=manager.cache.clock,
                                         owner_fixed=spec.owner_fixed)
            interval=spec.settings.cycle_interval
        else:
            if (spec.settings!=spec.dex.settings or spec.request.amount!=spec.settings.amount or
                    (spec.dex.stable_token==M_USDT)!=(spec.name=="METIS")):
                raise ValueError("paper NetSwap route mismatch")
            def leg(q,side,spec=spec):
                dex=spec.dex
                dex._require_fresh(q)
                intent=dex._prepare_intent(side.upper(),q,"0x"+"01"*20)
                if side=="buy" and intent.limit>dex.settings.allowance_cap*STABLE_SCALE:
                    raise RpcError("swap exceeds simulated allowance policy")
                amount=Decimal(q.amount)/NATIVE_SCALE
                stable="m.USDT" if spec.name=="METIS" else "m.USDC"
                limit=Decimal(intent.limit)/STABLE_SCALE
                cost=q.owner_cost(side)
                required=(("METIS",dex.settings.reserve+Decimal(intent.value)/NATIVE_SCALE),)
                if side=="buy":
                    required+=((stable,limit+cost),)
                return Leg("NetSwap","METIS",stable,side,amount,amount,
                           Decimal(q.buy if side=="buy" else q.sell)/STABLE_SCALE,limit,cost,ZERO,
                           None,None,required,"NetSwap router",q.received,q.expires,Evidence.INDICATIVE,
                           notes=("owner 0.3% aggregate cost",),source_timestamp=q.block_hash,
                           bound_available=False,asset_costs=((stable,cost),))
            interval=spec.settings.interval
        observe=spec.dex.observe_market if spec.name=="ORBS/USDC.e" else lambda spec=spec:metis_observe(spec.dex)
        worker=PaperWorker(spec.name,observe,leg,spec.request,manager.cache,ledger,
                                   spec.threshold,interval=interval,validity=manager.validity,
                                   clock=manager.cache.clock,enabled=spec.enabled)
        worker.retry=spec.retry_interval
        worker.read_seconds=spec.read_budget
        workers.append(worker)
    return tuple(workers)
