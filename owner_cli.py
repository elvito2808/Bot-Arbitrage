"""Installed operator menu. Run from the root-owned installation only."""
from dataclasses import asdict
from getpass import getpass, GetPassWarning
import json
import os
from pathlib import Path
import re
import subprocess
import warnings

from dotenv import dotenv_values
from dex.netswap import cli
from execution_journal import service_ownership
import metis_telegram as telegram
from paper_trading import read_balances, paper_summary
from shared_control import selected as shared_selected, stopped_history, journal_binding, dry_preflight, normal_preflight, verify_peer_stopped, approval_fingerprint
from service_setup import (BOT, STATE, TELEGRAM, SetupError, account, check_recovery, running,
                           save, verify_exchange, verify_rpc)

REQUEST = Path("/run/bot-arbitrage/request")


def secret(label):
    with warnings.catch_warnings():
        warnings.simplefilter("error", GetPassWarning)
        try:
            value = getpass(label + " (hidden, blank cancels): ")
        except GetPassWarning:
            raise SetupError("A private terminal is required.") from None
    if not value:
        raise KeyboardInterrupt
    return value


def trading_profile():
    return dict(key=secret("Metis private key"), kucoin=dict(key=secret("KuCoin API key"),
                secret=secret("KuCoin API secret"), passphrase=secret("KuCoin passphrase")),
                uid=secret("KuCoin UID"))


def telegram_profile():
    return dict(token=secret("Telegram bot token"), chat=secret("Private chat ID"), user=secret("Owner user ID"))


def check_telegram(data):
    token = data["token"]
    if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", token):
        raise SetupError("Invalid Telegram token format.")
    if not re.fullmatch("[1-9][0-9]*", data["user"]) or data["chat"] != data["user"]:
        raise SetupError("Enter matching positive owner and private chat IDs.")
    try:
        if telegram.api(token, "getMe")["is_bot"] is not True:
            raise ValueError
    except Exception:
        raise SetupError("Telegram token or connectivity check failed.") from None
    try:
        room = telegram.api(token, "getChat", chat_id=int(data["chat"]))
        if room["type"] != "private" or str(room["id"]) != data["user"]:
            raise ValueError
    except Exception:
        raise SetupError("Private chat unavailable. Open the bot, send /start and verify both IDs.") from None


def check_trading(data):
    wallet, uid, credentials, _ = account(data)
    check_recovery(cli.execution_history(BOT/"journals.json"), wallet, uid)
    verify_exchange(uid, credentials)


def legacy(path):
    if path.parent == TELEGRAM and (TELEGRAM/"token").is_file():
        ids = dotenv_values(TELEGRAM/"owner.env", interpolate=False)
        return dict(token=(TELEGRAM/"token").read_text().strip(),
                    user=ids["OWNER_USER_ID"], chat=ids["OWNER_CHAT_ID"])
    if path.parent == BOT/"credentials" and (path.parent/"metis-signing-key").is_file():
        wallet = dotenv_values(BOT/"readonly.env", interpolate=False)["METIS_ACCOUNT_ADDRESS"]
        uid, credentials, key = cli.account_files(path.parent, wallet)
        return dict(uid=uid, kucoin=asdict(credentials), key=key)


def collect(path, prompt, check, *, replace=False):
    while True:
        try:
            if not replace and path.is_file():
                data = json.loads(path.read_text())
                check(data)
                return False
            data = None if replace else legacy(path)
            if data is None:
                data = prompt()
            check(data)
            save(path, json.dumps(data))
            return True
        except (ValueError, KeyError, TypeError) as error:
            print(str(error) if isinstance(error, SetupError) else "Invalid stored credential record.")
            if input("Enter replacement now? [y/N] ").strip().lower() != "y":
                raise SetupError("Cancelled. Stored credentials unchanged.") from None
            replace = True


def companion(*, replace=False):
    path = TELEGRAM/"profile"
    # A Telegram outage must never veto a previously configured trading start.
    if not replace and path.is_file():
        try:
            stored = json.loads(path.read_text())
            if (re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", stored["token"])
                    and re.fullmatch("[1-9][0-9]*", stored["user"]) and stored["chat"] == stored["user"]):
                return
        except (ValueError, TypeError, KeyError):
            pass
        print("Invalid saved Telegram settings.")
        replace = True
    collect(path, telegram_profile, check_telegram, replace=replace)
    try:
        subprocess.run(["systemctl", "restart", "metis-telegram.service"], check=True, capture_output=True)
    except (OSError, subprocess.SubprocessError):
        print("Telegram unavailable. Check companion service status.")


def require_stopped():
    if cli.service_state() not in ("inactive", "failed"):
        raise SetupError("Stop the trading service safely first.")


def disarm():
    running(STATE, False)
    (BOT/"approved-mode").unlink(missing_ok=True)
    (BOT/"shared-approved.json").unlink(missing_ok=True)


def select_mode():
    target = {"1": "Dry-Run", "2": "Normal"}.get(input("1. Dry-Run  2. Normal  0. Back\n> ").strip())
    if not target:
        return
    with cli.operator_lock():
        previous = cli.config(cli.CONFIG)[0].mode
        if previous == target:
            return target
        if cli.service_state() == "active":
            if input("Safely stop before changing mode? [y/N] ").lower() != "y":
                return
            if telegram.control("stop_bot", request=REQUEST) != "Stopped":
                raise SetupError("Safe stop unverified. Mode unchanged.")
        require_stopped()
        with service_ownership(STATE):
            commit_stopped_mode(previous, target)
        print(target, "selected. Explicit Start required.")
        return target


def commit_stopped_mode(previous, target):
    """Caller has verified stopped state and holds operator/service ownership."""
    if shared_selected():
        stopped_history(STATE)
        if journal_binding(STATE)[0] is None:cli.check_transition(previous)
    else:
        cli.check_transition(previous)
    disarm()
    cli.edit(cli.CONFIG, "mode", target, mode_change=True)


def prepare_dry_run():
    """Shared offline preflight; caller holds operator and service ownership."""
    if cli.config(cli.CONFIG)[0].mode != "Dry-Run":
        raise SetupError("Select Dry-Run from the local CLI.")
    if shared_selected():
        try:
            verify_peer_stopped()
            dry_preflight(BOT,STATE)
            if journal_binding(STATE)[0] is None:cli.check_transition("Dry-Run")
        except Exception:raise SetupError("Shared Dry-Run requires stopped peer, reconciled history and explicit paper balances.") from None
    else:
        cli.check_transition("Dry-Run")
        read_balances(BOT/"balances.json")


def approve(mode):
    if shared_selected():
        if mode=="Normal":
            # Local root-only operation under stopped service ownership.
            # Bind identity, not secret material, to the existing start marker.
            from eth_account import Account
            wallet,uid,_,_=account(json.loads((BOT/"credentials/profile").read_text()))
            polygon=Account.from_key((BOT/"credentials/polygon-key").read_text().strip()).address.lower()
            identity={"account":uid,"metis_wallet":wallet.lower(),"polygon_wallet":polygon}
            save(BOT/"shared-normal-identity.json",json.dumps(identity),group=cli.CONFIG.stat().st_gid)
        save(BOT/"shared-approved.json",json.dumps(approval_fingerprint(BOT,mode)),group=cli.CONFIG.stat().st_gid)
    save(BOT/"approved-mode",mode,group=cli.CONFIG.stat().st_gid)


def action(command,*,preserve_dry_workers=False):
    if command not in ("start", "stop", "restart", "status"):
        raise SetupError("Unsupported operation.")
    with cli.operator_lock():
        current = cli.service_state()
        if command == "status":
            print("Mode", cli.config(cli.CONFIG)[0].mode, "| service", current,
                  "| reboot intent", "running" if (STATE/"running").is_file() else "stopped")
            print("Telegram", subprocess.run(["systemctl", "is-active", "metis-telegram.service"],
                                             capture_output=True, text=True).stdout.strip() or "unknown")
            return
        if current == "active":
            if command == "start":
                if not preserve_dry_workers:
                    from independent_worker_operator import group_start
                    group_start()
                print("Already running.")
                return
            result=telegram.control(command+"_bot", request=REQUEST)
            print(result)
            if command=="stop" and result=="Stopped":
                from independent_worker_operator import group_stop
                group_stop()
            return
        require_stopped()
        with service_ownership(STATE):
            if command == "stop":
                running(STATE, False)
                from independent_worker_operator import group_stop
                group_stop()
                print("Stopped. Reboot intent cleared.")
                return
            mode = cli.config(cli.CONFIG)[0].mode
            if mode == "Normal":
                if shared_selected():
                    try:normal_preflight(BOT,STATE)
                    except Exception:raise SetupError("Shared Normal not ready. Use Shared QuickSwap settings and the protected local journals.") from None
                else:
                    verify_rpc()
                    collect(BOT/"credentials/profile", trading_profile, check_trading)
            else:
                prepare_dry_run()
            companion()
            if not preserve_dry_workers:
                from independent_worker_operator import group_start
                group_start()
            approve(mode)
        print(telegram.control("start_bot", request=REQUEST))


def credentials():
    if shared_selected():raise SetupError("Use Shared QuickSwap settings for the common account and Polygon key.")
    with cli.operator_lock():
        require_stopped()
        with service_ownership(STATE):
            if cli.config(cli.CONFIG)[0].mode != "Normal":
                raise SetupError("Trading credentials can only be updated in stopped Normal mode.")
            verify_rpc()
            disarm()
            collect(BOT/"credentials/profile", trading_profile, check_trading, replace=True)
            print("Saved. Explicit Start required.")


def balances():
    if shared_selected():
        print("Use Shared QuickSwap settings → Shared balances/history. Stored paper balances are not real funds.")
        return
    path = BOT/"balances.json"
    if cli.config(cli.CONFIG)[0].mode == "Normal":
        from main_bot import _market, _metis_worker
        wallet, _, keys, _ = account(json.loads((BOT/"credentials/profile").read_text()))
        os.environ["METIS_ACCOUNT_ADDRESS"] = wallet
        worker, market = _metis_worker(None), _market(False)
        market.rest.credentials = keys
        from dex.netswap.config import M_USDT, M_USDC, STABLE_SCALE, NATIVE_SCALE
        from decimal import Decimal
        for label, token in (("m.USDT", M_USDT), ("m.USDC", M_USDC)):
            b = worker.dex.balances(wallet, token=token)
            print("NetSwap", label, Decimal(b.stable)/STABLE_SCALE, "METIS", Decimal(b.native)/NATIVE_SCALE)
        for symbol, row in market.balances(refresh=True).items():
            if symbol in ("METIS", "USDT"):
                print("KuCoin available", symbol, row.available)
        return
    print("Dry-Run starting balances", read_balances(path))
    data = paper_summary(STATE/"paper.sqlite3")
    if data:
        print("Latest paper inventory", data["balances"])
    if input("Edit starting balances for next session? [y/N] ").lower() != "y":
        return
    with cli.operator_lock(), service_ownership(STATE):
        require_stopped()
        if cli.config(cli.CONFIG)[0].mode != "Dry-Run":
            raise SetupError("Select Dry-Run first.")
        raw = json.loads(path.read_text())
        for venue, assets in (("NetSwap", ("METIS", "m.USDT", "m.USDC")), ("KuCoin", ("METIS", "USDT"))):
            for asset in assets:
                value = input(f"{venue} {asset} (blank keeps current): ").strip()
                if value:
                    raw[venue][asset] = value
        candidate = BOT/"balances.candidate"
        try:
            save(candidate, json.dumps(raw), group=path.stat().st_gid)
            read_balances(candidate)
            save(path, candidate.read_text().strip(), group=path.stat().st_gid)
        finally:
            candidate.unlink(missing_ok=True)


def menu(*, diagnostics=None, shared=None):
    """Metis operator controls; the application entrypoint may supply diagnostics."""
    if os.geteuid():
        raise SystemExit("Use sudo metis-bot.")
    extra = ("11. Read-only DEX diagnostics\n" if diagnostics is not None else "")+("12. Shared QuickSwap settings\n" if shared is not None else "")
    while True:
        try:
            choice = input("\nBOT-ARBITRAGE\n1. Select Mode\n2. Start\n3. Stop\n4. Restart\n5. Status\n"
                           "6. Configuration (NetSwap and profit)\n7. Balances\n8. Logs\n"
                           "9. Telegram Settings\n10. Update Normal credentials\n"
                           f"{extra}0. Exit\n> ").strip()
            if choice == "0":
                return
            if choice == "1":
                select_mode()
            elif choice in ("2", "3", "4", "5"):
                action({"2": "start", "3": "stop", "4": "restart", "5": "status"}[choice])
            elif choice == "6":
                cli.menu()
            elif choice == "7":
                balances()
            elif choice == "8":
                cli.logs(input("7. Console  8. Trades  9. Errors  0. Back\n> ").strip())
            elif choice == "9":
                with cli.operator_lock():
                    print("Telegram profile", "saved" if (TELEGRAM/"profile").is_file() else "not configured")
                    if input("Set or replace Telegram credentials? [y/N] ").lower() == "y":
                        companion(replace=True)
            elif choice == "10":
                credentials()
            elif choice == "11" and diagnostics is not None:
                diagnostics()
            elif choice == "12" and shared is not None:
                shared()
        except EOFError:
            return
        except KeyboardInterrupt:
            print("Cancelled. Verify status before repeating an action.")
        except SetupError as error:
            print(error)
        except Exception:
            print("Operation unavailable. Check configuration, credentials, history and service state.")
