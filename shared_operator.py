"""Private terminal setup and recovery status. No web credential operations."""
import json
import os
from pathlib import Path
import subprocess
from contextlib import contextmanager

from control_protocol import NETSWAP, QUICKSWAP
from configuration_schema import GENERAL, fields
from worker_broker import Broker
from settings_store import SettingsStore
from shared_control import selected, stopped_history, journal_binding, verify_peer_stopped
from execution_journal import service_ownership
from service_setup import BOT, STATE, save, account, verify_exchange, SetupError
from dex.netswap import cli
from paper_trading import read_balances, default_shared_balances
from shared_workers import paper_inventory
import owner_cli


@contextmanager
def stopped():
    with cli.operator_lock(), service_ownership(STATE):
        owner_cli.require_stopped()
        if (STATE/"running").is_file():raise SetupError("Clear reboot intent with Safe Stop first")
        verify_peer_stopped()
        stopped_history(STATE)
        yield


def edit(scope):
    store=SettingsStore(Broker())
    result=store.dispatch({"action":"config_get","scope":scope})
    view=result.get("config")
    if result["result"]!="success" or not view:raise SetupError("Configuration unavailable")
    specs=[f for f in fields(scope) if f["editable"] and (scope==GENERAL and f["group"]=="Shared execution"
            or scope==QUICKSWAP and (f["key"].startswith("qs_") or f["key"] in ("enabled","interval","retry","validity")))]
    for i,f in enumerate(specs,1):
        print(i, f["label"], view["values"][f["key"]], "(effective:",view["effective"][f["key"]],")")
    choice=input("Setting number (0 back): ").strip()
    if not choice.isdigit() or not 1<=int(choice)<=len(specs):return
    f=specs[int(choice)-1]
    raw=input("New value (blank cancels; true/false for boolean): ").strip()
    if not raw:return
    if f["kind"]=="boolean":
        if raw.lower() not in ("true","false"):raise SetupError("Expected true or false")
        value=raw.lower()=="true"
    elif f["kind"]=="integer":value=int(raw)
    else:value=raw
    if input("Save settings without starting a service? [y/N] ").strip().lower()!="y":return
    result=store.dispatch(dict(action="config_save",scope=scope,expected=view["revision"],values=view["values"]|{f["key"]:value}))
    print("Saved. Explicit Start required." if result["result"]=="success" else "Not verified. Review current configuration.")


def configure_paper():
    with stopped():
        if cli.config(cli.CONFIG)[0].mode!="Dry-Run":raise SetupError("Select Dry-Run first")
        path=BOT/"shared-balances.json"
        if path.exists():
            values=paper_inventory(json.loads(path.read_text()))
        else:
            values=default_shared_balances()
            # Preserve explicitly configured legacy balances; do not silently
            # replace an owner's custom or zero allocation.
            if (BOT/"balances.json").exists():
                for venue,assets in read_balances(BOT/"balances.json").items():
                    values[venue].update(assets)
        print("Paper inventory only. Existing stored ledger balances and trade history will not be reset.")
        for venue,assets in default_shared_balances().items():
            for asset in assets:
                current=values[venue].get(asset)
                entered=input(f"Paper {venue} {asset}"+(f" [{current}]" if current is not None else " (explicit value required)")+": ").strip()
                if not entered and current is None:raise SetupError("Enter each new paper balance explicitly; nothing changed")
                if entered:values[venue][asset]=entered
        values=paper_inventory(values)
        if input("Save initial allocation for missing paper assets only? [y/N] ").strip().lower()!="y":return
        save(path,json.dumps(values,default=str),group=cli.CONFIG.stat().st_gid)
        print("Saved initial allocation; existing assets and history preserved.")


def restore_default_paper():
    """Explicit local reallocation; no start, no real balance changes."""
    with cli.operator_lock():
        with service_ownership(STATE):
            owner_cli.require_stopped()
            if (STATE/"running").is_file():raise SetupError("Safe Stop first")
            verify_peer_stopped();stopped_history(STATE)
            if not selected() or cli.config(cli.CONFIG)[0].mode!="Dry-Run":
                raise SetupError("Select shared Dry-Run first")
            values=default_shared_balances()
            for venue,assets in values.items():
                print(venue, ", ".join(f"{asset}={amount}" for asset,amount in assets.items()))
            print("This replaces the listed current and initial hypothetical balances. Existing simulated trade history is preserved.")
            if input("Apply these Dry-Run defaults now? [y/N] ").strip().lower()!="y":return
            path=BOT/"shared-balances.json"
            if path.exists():
                existing=paper_inventory(json.loads(path.read_text()))
                if "KCS" in existing["KuCoin"]:
                    values["KuCoin"]["KCS"]=str(existing["KuCoin"]["KCS"])
            save(path,json.dumps(values),group=cli.CONFIG.stat().st_gid)
        # The child holds the service/execution locks and writes SQLite as its
        # owner. Keep the operator fence across both phases.
        try:
            subprocess.run(["/usr/sbin/runuser","-u","metis-bot","--",
                 "/opt/metis-bot/.venv/bin/python","-EsB","-m","shared_service","--restore-paper-defaults"],
                 cwd="/opt/metis-bot",check=True,capture_output=True,timeout=20)
        except (OSError,subprocess.SubprocessError):
            raise SetupError("Initial allocation saved; ledger update not verified. Keep stopped and inspect Balances before retry.") from None
        print("Dry-Run inventory restored. History retained. Start explicitly; the first observation refreshes the panel.")


def prepare_journal():
    # The unprivileged service process obtains both ownership locks itself.
    with cli.operator_lock():
        owner_cli.require_stopped()
        if (STATE/"running").is_file():raise SetupError("Safe Stop first")
        verify_peer_stopped();stopped_history(STATE)
        if input("Initialize a NEW Polygon journal (never replace an existing journal)? [y/N] ").lower()!="y":return
        subprocess.run(["/usr/sbin/runuser","-u","metis-bot","--",
             "/opt/metis-bot/.venv/bin/python","-EsB","-m","shared_service","--bootstrap-polygon"],
             cwd="/opt/metis-bot",check=True,capture_output=True,timeout=20)
        print("New Polygon journal initialized. Normal is not armed.")


def configure_credentials():
    from eth_account import Account
    with stopped():
        if not selected():raise SetupError("Select shared execution first")
        owner_cli.disarm()
        target=BOT/"credentials"/"profile"
        data=json.loads(target.read_text()) if target.is_file() else owner_cli.trading_profile()
        _,uid,credentials,_=account(data)
        bound,_=journal_binding(STATE)
        if bound is not None and bound!=uid:raise SetupError("Existing shared account binding cannot be changed")
        key=owner_cli.secret("Polygon private key")
        try:Account.from_key(key)
        except Exception:raise SetupError("Invalid Polygon private key") from None
        verify_exchange(uid,credentials)  # read-only; never places an order
        if input("Save shared local credentials without arming Normal? [y/N] ").lower()!="y":return
        if not target.is_file():save(target,json.dumps(data))
        save(BOT/"credentials"/"polygon-key",key)
        print("Saved. Normal requires a separately approved final setup and explicit local Normal Start.")


def history():
    from finance_history import History
    from finance_reader import FinanceReader
    mode=cli.config(cli.CONFIG)[0].mode
    data=History()
    print("Mode:",mode,"shared selection:",selected())
    uid,pending=journal_binding(STATE)
    print("Global recovery hold:", "pending or incomplete" if pending else "no open record observed")
    if mode=="Dry-Run":
        print("Stored hypothetical inventory:",data.inventory())
    else:
        live=FinanceReader(Broker()).live()
        print("Verified current balance frame:",live["balance"] if live["mode"]==mode and live["balance"] else "Unavailable (no fresh evidence)")
    print("Recorded summary:",data.totals(mode))
    print("Recent QuickSwap records:",data.page(mode,"USDC.e","all",None,None,None)["records"][:5])
    if pending:
        print("Retain journal. Exact-identity reconciliation only; no automatic replay or manual release from this menu.")


def quotes():
    from telemetry_reader import Reader
    live=Reader(Broker()).live(QUICKSWAP)
    print("QuickSwap",live["mode"],live["state"],live["price_state"])
    for row in live["quotes"]:
        print(row["venue"],row["base"]+"/"+row["quote"],"volume",row["amount"],
              "buy",row["buy_price"],"sell",row["sell_price"],"valid until",row["expires_at"])
    if not live["quotes"]:print("No fresh verified prices.")
    for row in live["health"]:print(row["venue"],row["status"],row["reason"])


def menu():
    if os.geteuid()!=0:raise SetupError("Use the local root owner CLI")
    actions={"1":lambda:edit(GENERAL),"2":lambda:edit(QUICKSWAP),"3":configure_paper,
             "4":prepare_journal,"5":configure_credentials,"6":history,"7":quotes,"8":restore_default_paper}
    while True:
        try:
            choice=input("\nSHARED EXECUTION\n1. Shared service & KuCoin validity\n2. QuickSwap settings\n"
                        "3. Paper allocation\n4. Initialize Polygon journal\n5. Local Normal credentials\n"
                        "6. Shared balances/history and recovery status\n7. QuickSwap live quotes and connection status\n8. Restore default Dry-Run inventory\n0. Back\n> ").strip()
            if choice=="0":return
            if choice in actions:actions[choice]()
        except (KeyboardInterrupt,EOFError):return
        except SetupError as error:print(error)
        except Exception:print("Operation not verified. Check stopped state, configuration and journal history.")
