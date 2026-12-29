"""Installed owner CLI hierarchy. Worker-local actions must never silently
redirect to the other Worker. The managed Workers have independent cooperative lifecycle. The legacy host
mode still authorizes Normal capability; each Worker chooses its own mode.
"""
import os

import owner_cli as owner
from control_protocol import NETSWAP, QUICKSWAP, UNITS
from configuration_schema import GENERAL, fields
from worker_broker import Broker
from settings_store import SettingsStore
from shared_control import selected
from service_setup import SetupError
from operator_console import follow

WORKERS=(("NetSwap",NETSWAP),("QuickSwap",QUICKSWAP),("MMFinance","cronos_mmfinance_v2"),("Ubeswap","celo_ubeswap_v2"))
ACTIONS={"1":"start","2":"stop","3":"restart","4":"status"}


def guarded(operation):
    try:operation()
    except (EOFError,KeyboardInterrupt):print("Cancelled.")
    except SetupError as error:print(error)
    except Exception:print("Operation not verified. Check Worker status and configuration.")


def status(worker,broker=None):
    row=(broker or Broker()).observation_status(worker)
    print(f"{dict((w,n) for n,w in WORKERS)[worker]}: {row['state']} | Mode: {row['mode']} | PID: {row['pid']}")
    if worker in (NETSWAP,QUICKSWAP) and selected():
        from independent_worker_operator import status as individual
        intent,actual=individual(worker)
        print(f"Cycle controller: {actual} | Selected mode: {intent['mode']} | Requested: {intent['run']}")
    return row


def peer_action(worker,action,broker=None):
    broker=broker or Broker()
    row=broker.status(worker)
    if action=="status":return status(worker,broker)
    if action not in row["actions"]:
        print(f"{worker}: {action} not available ({row['state']}).")
        return
    result=broker.operate(worker,action,row["revision"])
    print(f"{worker}: {action} {result['result']}.")


def worker_action(worker,action):
    if action=="status":
        return status(worker)
    if worker in (NETSWAP,QUICKSWAP) and selected():
        from independent_worker_operator import command
        return command(worker,action)
    if worker==NETSWAP:return owner.action(action)
    return peer_action(worker,action)


def global_action(action):
    if action=="status":
        for _,worker in WORKERS:guarded(lambda w=worker:status(w))
        return
    shared=selected()
    # Group controls are explicitly group-wide. QuickSwap is represented by
    # the common host when selected; never issue a second group start/restart.
    guarded(lambda:owner.action(action))
    for _,worker in WORKERS[1:]:
        if shared and worker==QUICKSWAP:continue
        guarded(lambda w=worker:peer_action(w,action))


def select_mode(worker):
    if worker in (NETSWAP,QUICKSWAP) and selected():
        from independent_worker_operator import command
        target={"1":"Normal","2":"Dry-Run"}.get(input("1. Normal  2. Dry-Run  0. Back\n> ").strip())
        if target:return command(worker,"mode",target)
        return
    if worker==NETSWAP:return owner.select_mode()
    print("Read-only mode. Normal/Dry-Run execution is not available for this Worker.")


def edit(scope,predicate=lambda field:True,*,store=None):
    store=store or SettingsStore(Broker())
    result=store.dispatch(dict(action="config_get",scope=scope))
    view=result.get("config")
    if result["result"]!="success" or not view:raise SetupError("Configuration unavailable.")
    specs=[f for f in fields(scope) if predicate(f)]
    for i,f in enumerate(specs,1):
        key=f["key"]
        print(f"{i}. {f['label']}: {view['values'][key]} {f['unit']} (effective: {view['effective'][key]})"+
              (" [read-only]" if not f["editable"] else ""))
    choice=input("Setting number (0 Back): ").strip()
    if not choice.isdigit() or not 1<=int(choice)<=len(specs):return
    f=specs[int(choice)-1]
    if not f["editable"] or not view["writable"]:
        print("Setting not writable in current service state.");return
    raw=input("New value (blank cancels; inherit uses general settings): ").strip()
    if not raw:return
    if raw=="inherit" and f["inherit"]:value=None
    elif f["kind"]=="boolean":
        if raw.lower() not in ("true","false"):raise SetupError("Use true or false.")
        value=raw.lower()=="true"
    elif f["kind"]=="integer":value=int(raw)
    else:value=raw
    result=store.dispatch(dict(action="config_save",scope=scope,expected=view["revision"],values=view["values"]|{f["key"]:value}))
    print("Saved. Explicit Start required." if result["result"]=="success" else "Not saved: "+result["result"])


def configuration(worker):
    if worker==NETSWAP:
        return edit(worker,lambda f:f["group"]!="KuCoin" and f["key"]!="mode")
    if worker==QUICKSWAP and selected():
        # All runtime and risk fields, but the owner-approved fixed pair stays fixed.
        from shared_operator import prepare_journal
        print("1. Worker settings\n2. Initialize Polygon journal\n0. Back")
        choice=input("> ").strip()
        if choice=="1":return edit(worker,lambda f:f["group"]!="Market")
        if choice=="2":return prepare_journal()
        return
    return edit(worker)


def console(worker,kind):
    shared=selected()
    usdc=False
    if worker==NETSWAP:
        settings,_=owner.cli.config(owner.cli.CONFIG)
        usdc=settings.usdc is not None
    follow(worker,kind,shared=shared,usdc=usdc)


def profit(worker):
    if worker not in (NETSWAP,QUICKSWAP) or worker==QUICKSWAP and not selected():
        print("Read-only Worker; no arbitrage profit.");return
    from finance_history import History
    mode=owner.cli.config(owner.cli.CONFIG)[0].mode
    if selected():
        from independent_worker_operator import status as individual
        mode=individual(worker)[0]["mode"]
    routes=("m.USDT","m.USDC") if worker==NETSWAP else ("USDC.e",)
    result=History().totals(mode,routes=routes)
    print(mode,dict((w,n) for n,w in WORKERS)[worker],result["summary"])


def worker_menu(name,worker):
    actions={"1":lambda:select_mode(worker),"2":lambda:worker_action(worker,"start"),
             "3":lambda:worker_action(worker,"stop"),"4":lambda:worker_action(worker,"restart"),
             "5":lambda:worker_action(worker,"status"),"6":lambda:configuration(worker),
             "7":lambda:console(worker,"console"),"8":lambda:console(worker,"trades"),
             "9":lambda:console(worker,"errors"),"10":lambda:profit(worker)}
    while True:
        choice=input(f"\n{name}\n1. Select Mode (Normal or Dry-Run)\n2. Start\n3. Stop\n4. Restart\n5. Status\n6. Configuration\n"
                     "7. Console\n8. Arbitrage Log\n9. Error Log\n10. Profit\n0. Back\n> ").strip()
        if choice=="0":return
        if choice in actions:guarded(actions[choice])


def workers_menu():
    entries={str(i):row for i,row in enumerate(WORKERS,1)}
    while True:
        choice=input("\nWORKERS\n"+"\n".join(f"{i}. {n}" for i,(n,_) in entries.items())+"\n0. Back\n> ").strip()
        if choice=="0":return
        if choice in entries:worker_menu(*entries[choice])


def kucoin_menu():
    from shared_operator import configure_credentials
    while True:
        choice=input("\nKUCOIN (common account)\n1. Shared price validity (producer refresh: 15s)\n2. KuCoin request and order settings\n"
                     "3. Local Normal credentials\n4. Provision host Normal capability (stopped host only)\n0. Back\n> ").strip()
        if choice=="0":return
        if choice=="1":guarded(lambda:edit(GENERAL,lambda f:f["key"]=="kucoin_validity"))
        elif choice=="2":guarded(lambda:edit(NETSWAP,lambda f:f["group"]=="KuCoin"))
        elif choice=="3":guarded(configure_credentials if selected() else owner.credentials)
        elif choice=="4":
            def capability():
                owner.require_stopped()
                from independent_worker_operator import TRIAL_DROPIN
                from pathlib import Path
                if Path(TRIAL_DROPIN).exists():raise SetupError("Dry-Run trial guard is installed; Normal cannot be armed here.")
                if owner.select_mode()=="Normal":
                    from execution_journal import service_ownership
                    with owner.cli.operator_lock(),service_ownership(owner.STATE):
                        owner.require_stopped()
                        if owner.shared_selected():owner.normal_preflight(owner.BOT,owner.STATE)
                        else:
                            owner.verify_rpc()
                            owner.collect(owner.BOT/"credentials/profile",owner.trading_profile,owner.check_trading)
                        owner.approve("Normal")
                    print("Normal capability approved. No Worker started. Start from CLI or web panel.")
            guarded(capability)


def balances_menu():
    if not selected():return owner.balances()
    from shared_operator import history,configure_paper,restore_default_paper
    while True:
        choice=input("\nBALANCES\n1. Shared inventory and history\n2. Paper allocation (Dry-Run)\n3. Restore default Dry-Run inventory\n0. Back\n> ").strip()
        if choice=="0":return
        if choice=="1":guarded(history)
        elif choice=="2":guarded(configure_paper)
        elif choice=="3":guarded(restore_default_paper)


def telegram_settings():
    with owner.cli.operator_lock():
        print("Telegram profile", "saved" if (owner.TELEGRAM/"profile").is_file() else "not configured")
        if input("Set or replace Telegram credentials? [y/N] ").strip().lower()=="y":owner.companion(replace=True)


def menu():
    if os.geteuid():raise SystemExit("Use sudo metis-bot.")
    actions={**{key:lambda a=action:global_action(a) for key,action in ACTIONS.items()},
             "5":workers_menu,"6":kucoin_menu,"7":balances_menu,"8":telegram_settings}
    while True:
        try:
            choice=input("\nBOT-ARBITRAGE\n1. Start\n2. Stop\n3. Restart\n4. Status\n\n5. Workers\n6. KuCoin\n7. Balances\n8. Telegram Settings\n\n9. Exit\n> ").strip()
            if choice=="9":return
            if choice in actions:guarded(actions[choice])
        except (KeyboardInterrupt,EOFError):return
