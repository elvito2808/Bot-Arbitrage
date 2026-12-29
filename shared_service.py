"""Installed managed composition for two independent Workers and one coordinator.

The existing metis-bot systemd service owns the process and fence. The
read-only Polygon peer is mutually exclusive with shared service selection.
Nothing in this module enables, installs or starts a unit.
"""
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from threading import Event, Thread
from time import time
import json
import os
import sqlite3
from contextlib import closing

from control_protocol import NETSWAP, QUICKSWAP
from peer_configuration import profile, runtime, make_pair, GENERAL
from shared_control import selected, read_config, journal_binding, verify_peer_stopped, approved, normal_identity
from settings_store import shared_identity
from dex.netswap import NetSwap, Deployment
from dex.netswap.config import M_USDT, M_USDC, metis_endpoint
from dex.netswap.normal import execution_history, ReadinessError
from dex.quickswap.client import QuickSwap
from dex.quickswap.config import PAIR, RPC_URL
from dex.quickswap.execution import Settings as QuickSettings, Journal as PolygonJournal
from connection_config import resolve
from rpc import ReadOnlyRpc
from kucoin.client import KuCoin, FeePolicy
from kucoin.transport import ClassicRest
from kucoin.price_manager import Cache, Manager, Request
from execution_model import Policy
from shared_runtime import NormalSpec, PaperSpec, bind_normal, bind_dry_run, verify_account
from shared_execution import SharedCoordinator
from shared_journal import SharedJournal
from shared_workers import paper_inventory
from main_bot import run_workers
from owner_pricing import KUCOIN_SPOT_FEE
from service_setup import account, running
import notify_events as notify
import telemetry_writer as telemetry

D=Decimal


def paths_for(config_dir,state,*,config_owner=0):
    manifest=read_config(Path(config_dir)/"journals.json",private=True,owner=config_owner)
    expected={k:str(Path(state)/(k+".sqlite3")) for k in ("netswap","kucoin")}
    if manifest!=expected:raise ReadinessError("Shared service requires the original fixed journal files")
    return expected|{"quickswap":str(Path(state)/"quickswap.sqlite3")}


def check_history(config_dir,state,ownership,*,require_empty,config_owner=0):
    paths=paths_for(config_dir,state,config_owner=config_owner)
    uid,pending=journal_binding(state)
    if require_empty and pending:raise ReadinessError("Unresolved history blocks Dry-Run")
    if uid is None:
        old=execution_history(Path(config_dir)/"journals.json")
        if old.open():raise ReadinessError("Reconcile all legacy trades before selecting the shared service")
    else:
        journal=SharedJournal(paths,uid,ownership,read_only=True)
        if not journal.settlement_history_complete() or require_empty and journal.open():
            raise ReadinessError("Shared journal requires recovery")
    return paths


def bootstrap_polygon(config_dir,state,ownership,*,config_owner=0):
    """Explicit stopped-only local bootstrap; never create missing history on start."""
    if ownership() is not True:raise ReadinessError("Execution ownership required")
    paths=check_history(config_dir,state,ownership,require_empty=True,config_owner=config_owner)
    path=Path(paths["quickswap"])
    if path.exists():raise ReadinessError("Polygon journal already exists; no replacement")
    PolygonJournal(path,initialize=True)


def migrate_paper(path,initial,ownership):
    """Add only new venues/assets to existing hypothetical inventory atomically."""
    values=paper_inventory(initial)
    if ownership() is not True:raise ReadinessError("Execution ownership required")
    if not path.exists():return values
    info=path.lstat()
    import stat
    if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.geteuid() or info.st_mode&0o077:
        raise ReadinessError("Untrusted paper history")
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=rw",uri=True)) as db, db:
        db.execute("PRAGMA synchronous=FULL")
        db.execute("BEGIN IMMEDIATE")
        for table in ("paper_inventory","paper_initial_inventory"):
            row=db.execute(f"SELECT balances FROM {table} WHERE id=1").fetchone()
            if row is None:raise ReadinessError("Existing paper inventory requires review")
            data=json.loads(row[0])
            if "QuickSwap" not in data:
                if set(data)!={"NetSwap","KuCoin"} or "ORBS" in data["KuCoin"]:
                    raise ReadinessError("Inconsistent legacy paper inventory")
                data["QuickSwap"]=values["QuickSwap"]
                data["KuCoin"]["ORBS"]=values["KuCoin"]["ORBS"]
                validated=paper_inventory(data)
                db.execute(f"UPDATE {table} SET balances=? WHERE id=1",(json.dumps(validated,default=str),))
            else:
                paper_inventory(data)
    return values


def restore_paper_defaults(config_dir,state,ownership,*,config_owner=0):
    """Stopped-only service-account operation. Never touch Normal journals."""
    from paper_trading import PaperLedger, default_shared_balances
    from dex.netswap.service import config
    import stat
    if ownership() is not True or (state/"running").is_file():
        raise ReadinessError("Safe Stop first")
    if config(config_dir/"service.json")[0].mode!="Dry-Run":
        raise ReadinessError("Select Dry-Run first")
    stopped=journal_binding(state)[1]
    if stopped:raise ReadinessError("Resolve open execution history first")
    values=paper_inventory(read_config(config_dir/"shared-balances.json",private=True,owner=config_owner))
    defaults=paper_inventory(default_shared_balances())
    if any(values[venue][asset]!=amount for venue,assets in defaults.items() for asset,amount in assets.items()):
        raise ReadinessError("Explicit default allocation required")
    path=state/"paper.sqlite3"
    if not path.exists():
        if path.is_symlink():raise ReadinessError("Untrusted paper history")
        mask=os.umask(0o077)
        try:PaperLedger(path,values)
        finally:os.umask(mask)
    info=path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.geteuid() or info.st_nlink!=1 or info.st_mode&0o077:
        raise ReadinessError("Untrusted paper history")
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=rw",uri=True)) as db, db:
        db.execute("PRAGMA synchronous=FULL")
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS paper_reallocations (id INTEGER PRIMARY KEY, at REAL NOT NULL, before TEXT NOT NULL, restored TEXT NOT NULL)")
        old={};restored={}
        for table in ("paper_inventory","paper_initial_inventory"):
            row=db.execute(f"SELECT balances FROM {table} WHERE id=1").fetchone()
            if row is None:raise ReadinessError("Existing paper inventory requires review")
            old[table]=json.loads(row[0])
            # Preserve optional KCS, which is not part of this owner instruction.
            updated={venue:dict(assets) for venue,assets in values.items()}
            if "KCS" in old[table]["KuCoin"]:
                updated["KuCoin"]["KCS"]=old[table]["KuCoin"]["KCS"]
            restored[table]=paper_inventory(updated)
            db.execute(f"UPDATE {table} SET balances=? WHERE id=1",
                       (json.dumps(restored[table],default=str),))
        db.execute("INSERT INTO paper_reallocations(at,before,restored) VALUES (?,?,?)",
                   (time(),json.dumps(old),json.dumps(restored,default=str)))
    # Invalidate only the old Dry-Run display sample. The next actual engine
    # observation publishes immediately; Normal sample and events remain.
    try:
        display=state/telemetry.FILE
        data=telemetry.safe_read(display,os.geteuid())
        if data["worker_id"]==NETSWAP and data["schema_version"]==1:
            for field in ("stored_balances","balance_sampled_at"):
                data.get(field,{}).pop("Dry-Run",None)
            if data.get("balance") and data["balance"]["mode"]=="Dry-Run":
                data["balance"]=None
            telemetry.atomic(display,data)
    except (FileNotFoundError,ValueError,TypeError,KeyError):pass


def quick_settings(p):
    def wei(key):
        n,d=D(p[key]).as_integer_ratio()
        return n*10**18//d
    threshold=D(p["qs_profit_threshold"])
    if threshold<=0 or D(p["qs_fee_cap"])<=0:
        raise ReadinessError("Configure QuickSwap minimum profit and POL fee cap first")
    return QuickSettings(fee_cap=wei("qs_fee_cap"),reserve=wei("qs_reserve"),
         retry=p["retry"],max_attempts=p["qs_max_attempts"],receipt_timeout=p["qs_receipt_timeout"],
         deadline=p["qs_deadline"],quote_validity=p["validity"],slippage_bps=p["qs_slippage_bps"],
         gas_multiplier=p["qs_gas_multiplier"],balance_interval=p["qs_balance_interval"],
         liquidity_interval=p["qs_liquidity_interval"],cycle_interval=p["interval"])


def load_plan(settings_path,settings,*,peer_dir=None,config_owner=0):
    if peer_dir is None:
        from peer_configuration import PEER_DIR
        peer_dir=PEER_DIR
    general=profile(GENERAL,peer_dir,owner=config_owner)
    quick=runtime(QUICKSWAP,peer_dir,owner=config_owner)
    if not general["shared_execution"] or make_pair(QUICKSWAP,quick)!=PAIR or (
                quick["base_symbol"],quick["quote_symbol"])!=("ORBS","USDC.e"):
        raise ReadinessError("Shared service requires fixed ORBS/USDC.e market")
    qs=quick_settings(quick)
    versions={w:shared_identity(w,net_path=settings_path,peer_dir=peer_dir,owner=config_owner) for w in (NETSWAP,QUICKSWAP)}
    return general,quick,qs,versions


def build_dexes(settings,quick,qs):
    manifest=os.getenv("METIS_DEPLOYMENT_FILE")
    deployment=Deployment(**json.loads(Path(manifest).read_text())) if manifest else None
    def metis(s,stable):
        return NetSwap(ReadOnlyRpc(metis_endpoint()),deployment,s,stable_token=stable)
    rows=[("METIS",metis(settings,M_USDT),settings,settings.enabled)]
    if settings.usdc is not None:
        rows.append(("METIS/m.USDC",metis(settings.usdc,M_USDC),settings.usdc,settings.usdc.enabled))
    polygon=QuickSwap(ReadOnlyRpc(resolve(QUICKSWAP,lambda:RPC_URL),timeout=quick["timeout"],ipv4=quick["ipv4"]),
                      pair=PAIR,validity=qs.quote_validity)
    rows.append(("ORBS/USDC.e",polygon,qs,quick["enabled"]))
    return rows


def create_manager(state,settings,general,versions,dexes,fee):
    market_settings=replace(settings.kucoin,freshness=general["kucoin_validity"],interval=15)
    quote=FeePolicy("quote")
    requests={}
    for name,dex,policy,enabled in dexes:
        polygon=name=="ORBS/USDC.e"
        requests[name]=Request("ORBS-USDT" if polygon else "METIS-USDT",D(10000) if polygon else policy.amount,
            versions[QUICKSWAP if polygon else NETSWAP]+("-usdc" if name.endswith("m.USDC") else ""),
            quote,quote,fee if polygon else KUCOIN_SPOT_FEE,market_settings.slippage)
    manager=Manager(Cache(state/"shared-kucoin-prices.json"),requests.values(),interval=15,
                    validity=general["kucoin_validity"],client=KuCoin(market_settings))
    return manager,requests


def _provider(url,timeout):
    from web3 import HTTPProvider
    return HTTPProvider(url,request_kwargs={"timeout":timeout},exception_retry_configuration=None)


def _require_original_accounts(journal,metis_wallet,polygon_wallet,uid):
    expected={"NETSWAP":metis_wallet.lower(),"QUICKSWAP":polygon_wallet.lower(),"KUCOIN":uid}
    for t in journal.open():
        rows=json.loads(t["resources"])
        dex="QUICKSWAP" if t["worker"]=="ORBS/USDC.e" else "NETSWAP"
        if ({r["venue"] for r in rows}!={dex,"KUCOIN"} or
                any(r["account"].lower()!=expected[r["venue"]] for r in rows)):
            raise ReadinessError("Pending history requires original account and wallets")


def drain_once(coordinator,stop,draining,request=None):
    """Stop only between financial actions and after durable resolution."""
    request=notify.drain if request is None else request
    locked=coordinator is None or coordinator._gate.acquire(blocking=False)
    try:
        pending=not locked or bool(coordinator and coordinator.journal.open())
        if request(stop,blocked=pending):
            draining.set()
        return pending
    finally:
        if coordinator and locked:coordinator._gate.release()


def serve(settings_path,state,settings,stop,ownership,*,peer_dir=None,config_owner=0):
    """Called only by managed root service after explicit mode approval."""
    if ownership() is not True:raise ReadinessError("Shared service fence not held")
    config_dir=settings_path.parent
    general,quick,qs,versions=load_plan(settings_path,settings,peer_dir=peer_dir,config_owner=config_owner)
    if not os.getenv("METIS_MANAGED") or not approved(config_dir,settings.mode,peer_dir,owner=config_owner):
        raise ReadinessError("Explicit local CLI Start required")
    verify_peer_stopped()
    paths=check_history(config_dir,state,ownership,require_empty=settings.mode=="Dry-Run",config_owner=config_owner)
    dexes=build_dexes(settings,quick,qs)
    draining=Event()
    coordinator=None
    from independent_worker_control import Runtime,FILE
    independent=settings.mode=="Dry-Run" or (config_dir/FILE).exists()
    control=Runtime(config_dir,state,[row[0] for row in dexes],owner=config_owner,
                    normal_capable=settings.mode=="Normal") if independent else None
    def unchanged():
        try:
            now=load_plan(settings_path,settings,peer_dir=peer_dir,config_owner=config_owner)[3]
            return now==versions and approved(config_dir,settings.mode,peer_dir,owner=config_owner)
        except Exception:return False
    def read_mode():
        return settings.mode if not stop.is_set() and unchanged() else None
    def paper_workers(manager,req):
        initial=read_config(config_dir/"shared-balances.json",private=True,owner=config_owner)
        initial=migrate_paper(state/"paper.sqlite3",initial,ownership)
        specs=[PaperSpec(name,dex,req[name],policy,
                D(quick["qs_profit_threshold"]) if name=="ORBS/USDC.e" else policy.profit_threshold,
                None,lambda enabled=enabled:enabled and not draining.is_set() and unchanged(),
                retry_interval=qs.retry if name=="ORBS/USDC.e" else settings.retry_interval,
                read_budget=quick["budget"] if name=="ORBS/USDC.e" else 30,
                owner_fixed=name=="ORBS/USDC.e")
                for name,dex,policy,enabled in dexes]
        result=bind_dry_run(manager,specs,state/"paper.sqlite3",initial)
        if control is not None:
            for worker in result:
                worker.control=control
                enabled=worker.enabled
                worker.enabled=lambda worker=worker,enabled=enabled:enabled() is True and control.enabled(worker.name)
        return result
    if settings.mode=="Dry-Run":
        manager,req=create_manager(state,settings,general,versions,dexes,KUCOIN_SPOT_FEE)
        workers=paper_workers(manager,req)
    else:
        # Private keys only from systemd credentials; explicit local approval
        # binds both wallet identities and the authenticated shared account.
        from eth_account import Account
        directory=Path(os.environ["CREDENTIALS_DIRECTORY"])
        wallet,uid,credentials,metis_key=account(json.loads((directory/"account_profile").read_text()))
        polygon_key=(directory/"account_polygon-key").read_text().strip()
        polygon_wallet=Account.from_key(polygon_key).address.lower()
        expected={"account":uid,"metis_wallet":wallet.lower(),"polygon_wallet":polygon_wallet}
        if normal_identity(config_dir,owner=config_owner)!=expected:
            raise ReadinessError("Shared Normal approval does not match loaded identities")
        market_settings=replace(settings.kucoin,freshness=general["kucoin_validity"],interval=15)
        public=KuCoin(market_settings)
        client=KuCoin(market_settings,ClassicRest(market_settings,credentials,quotas=public.rest.quotas))
        manager,req=create_manager(state,settings,general,versions,dexes,KUCOIN_SPOT_FEE)
        manager.client=public
        verify_account(manager,client,credentials,uid)
        observed=SharedJournal(paths,uid,ownership,read_only=True)
        _require_original_accounts(observed,wallet,polygon_wallet,uid)
        pending=bool(observed.open())
        journal=SharedJournal(paths,uid,ownership)
        coordinator=SharedCoordinator(journal,ownership,read_mode)
        if control is not None:control.recovery_pending=lambda name:journal.trade(name) is not None
        # Reboot with pending history is recovery-only until explicit restart;
        # never reconstruct a lost in-memory hedge or retry authorization.
        coordinator.admit_new=lambda:not pending and not draining.is_set()
        def token_policy(q,w):
            return w.lower()==polygon_wallet and q.amount==PAIR.amount and unchanged()
        def active():return unchanged()
        specs=[]
        for name,dex,policy,enabled in dexes:
            polygon=name=="ORBS/USDC.e"
            endpoint=resolve(QUICKSWAP,lambda:RPC_URL) if polygon else metis_endpoint()
            specs.append(NormalSpec(name,dex,polygon_wallet if polygon else wallet,
                _provider(endpoint,quick["timeout"] if polygon else settings.kucoin.timeout),
                (lambda:polygon_key) if polygon else (lambda:metis_key),req[name],
                Policy(req[name].amount,D(quick["qs_profit_threshold"]) if polygon else policy.profit_threshold,
                       D(0) if polygon else policy.max_loss,0,policy.receipt_timeout),policy,
                fees=None,valuation=None,
                token_evidence=token_policy if polygon else None,
                token_current=token_policy if polygon else None,enabled=enabled,active=active,
                owner_fixed=polygon,
                retry_interval=settings.retry_interval,read_budget=quick["budget"] if polygon else 30,
                admit=(lambda name=name:control.enabled(name,"Normal")) if control else (lambda:True)))
        workers=bind_normal(coordinator,manager,client,credentials,specs,stop)
        if control is not None:
            for worker in workers:worker.control=control
            workers=(*workers,*paper_workers(manager,req))
        telemetry.send("permissions","verified")
    from shared_projection import Projection
    projection=Projection(state,settings,quick,versions,manager,coordinator)
    from logging_utils import worker_logging
    for worker in workers:
        name=worker.name if hasattr(worker,"name") else worker.route.name
        symbol={"ORBS/USDC.e":"QUICKSWAP","METIS":"METIS","METIS/m.USDC":"METIS_USDC"}[name]
        if name in projection.loggers:log,trades=projection.loggers[name]
        else:log,trades=worker_logging(symbol,state/"logs",level=quick["log_level"] if symbol=="QUICKSWAP" else settings.log_level,chain_id=137 if symbol=="QUICKSWAP" else 1088)
        worker.logger=log
        projection.loggers[name]=(log,trades)
        worker.observer=projection
        if control is not None:
            from shared_workers import supervise
            run=worker.run
            worker.run=lambda stop,worker=worker,run=run:supervise(worker,stop,control,run)
    def auxiliary():
        while not stop.is_set():
            try:
                # A stop/restart request first disarms *new* admission. Already
                # submitted actions are reconciled without replay; a pending
                # unresolved trade keeps the stop unverified instead of killing.
                pending=drain_once(coordinator,stop,draining)
                if not unchanged():
                    draining.set()
                    if not pending:stop.set()
                projection.balance(workers)
            except Exception:
                draining.set()
            try:projection.flush_logs()
            except Exception:pass  # console projection must not affect execution
            stop.wait(0.25)
    running(state,True)
    notify.configure(settings)
    notify.emit("config",text="Shared service: NetSwap and QuickSwap; KuCoin validity "+str(manager.validity)+" s")
    notify.emit("ok",key="Service startup")
    try:
        # No worker-owned lifetime lock; the service retains the fence until
        # all writer-capable threads and the producer have actually exited.
        return run_workers(workers,stop,
            auxiliaries=(Thread(target=manager.run,args=(stop,),daemon=True),
                         Thread(target=auxiliary,daemon=True)),shutdown_timeout=None,
            on_worker_failure=lambda w,e:notify.emit("error",key="Execution worker unavailable",critical=True))
    finally:projection.close()


def main():
    """Only explicit local bootstrap under installed service account & locks."""
    import sys
    from execution_journal import service_ownership, execution_ownership
    if os.geteuid()==0 or sys.argv[1:] not in (["--bootstrap-polygon"],["--restore-paper-defaults"],["verify"]):
        raise SystemExit("Use the protected local owner CLI or installer.")
    try:
        state=Path("/var/lib/metis-bot")
        if sys.argv[1]=="verify":
            from service_setup import provision
            verify=(lambda config,state,held:check_history(config,state,held,require_empty=True)) if selected() else None
            provision(Path("/etc/metis-bot"),state,fresh=False,verify_history=verify)
            return
        with service_ownership(state),execution_ownership() as held:
            if (state/"running").is_file():raise ReadinessError("Safe Stop first")
            if sys.argv[1]=="--restore-paper-defaults":
                if not selected():raise ReadinessError("Shared execution required")
                restore_paper_defaults(Path("/etc/metis-bot"),state,held)
            else:bootstrap_polygon(Path("/etc/metis-bot"),state,held)
    except Exception:raise SystemExit("Local operation blocked; verify stopped state and history.") from None


if __name__=="__main__":main()
