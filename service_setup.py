"""Local installation state and read-only startup checks. No service control here."""
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

from eth_account import Account
from kucoin.config import Settings
from kucoin.transport import ClassicRest, Credentials

BOT = Path("/etc/metis-bot")
TELEGRAM = Path("/etc/metis-telegram")
STATE = Path("/var/lib/metis-bot")


class SetupError(ValueError):
    """Fixed, safe operator messages only."""


def sync_directory(path):
    fd = os.open(path, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def save(path, text, *, group=None):
    """Durably replace a single record. Secret profiles never use group access."""
    with NamedTemporaryFile("w", dir=path.parent, delete=False) as stream:
        candidate = Path(stream.name)
        try:
            if group is not None:
                os.fchown(stream.fileno(), -1, group)
                os.fchmod(stream.fileno(), 0o640)
            stream.write(text + "\n")
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(candidate, path)
            sync_directory(path.parent)
        finally:
            candidate.unlink(missing_ok=True)


def running(state, requested):
    marker = state / "running"
    if requested:
        save(marker, "running")
    else:
        marker.unlink(missing_ok=True)
        sync_directory(state)


def account(profile):
    try:
        key = profile["key"]
        wallet = Account.from_key(key).address
    except Exception:
        raise SetupError("Invalid Metis private key.") from None
    try:
        credentials = Credentials(**profile["kucoin"])
        if credentials.version != "3":
            raise ValueError
    except (TypeError, ValueError, KeyError):
        raise SetupError("Invalid KuCoin Classic v3 API key, secret or passphrase.") from None
    uid = profile.get("uid")
    if not isinstance(uid, str) or not re.fullmatch("[1-9][0-9]*", uid):
        raise SetupError("Invalid KuCoin UID.")
    return wallet, uid, credentials, key


def check_recovery(journal, wallet, uid):
    """Do not redirect pending work to a newly entered account."""
    expected = {"NETSWAP": wallet.lower(), "KUCOIN": uid}
    for trade in journal.open():
        try:
            resources = json.loads(trade["resources"])
            seen = set()
            for item in resources:
                venue = item["venue"].upper()
                if item["account"].lower() != expected[venue]:
                    raise ValueError
                seen.add(venue)
            if seen != set(expected):
                raise ValueError
        except (ValueError, KeyError, TypeError, AttributeError):
            raise SetupError("Unresolved history requires the original wallet and KuCoin UID.") from None


def verify_exchange(uid, credentials):
    client = ClassicRest(Settings(), credentials)
    try:
        info = client.request("identity")
        if str(info["uid"]) != uid:
            raise SetupError("KuCoin UID does not match the authenticated account.")
        permissions = {s.strip().lower() for s in info["permission"].split(",")}
        if "spot" not in permissions:
            raise SetupError("KuCoin Spot permission missing.")
        if not isinstance(client.request("balances"), list):
            raise ValueError
    except SetupError:
        raise
    except Exception:
        raise SetupError("KuCoin read failed. Check API credentials, General access, IP, clock and connectivity.") from None


def verify_rpc():
    from dex.netswap import NetSwap
    from dex.netswap.config import metis_endpoint
    from rpc import ReadOnlyRpc
    try:
        NetSwap(ReadOnlyRpc(metis_endpoint()), None).connect()
    except Exception:
        raise SetupError("Metis chain check failed. Check RPC connectivity.") from None


def provision(config, state, *, fresh, verify_history=None):
    """Run only as metis-bot under both existing ownership locks."""
    from dex.netswap.execution import Journal
    from dex.netswap.normal import execution_history
    from dex.netswap.journal import NetSwapJournal
    from kucoin.orders import Orders
    from execution_journal import execution_ownership, service_ownership
    from dex.netswap.service import config as settings
    from paper_trading import read_balances
    settings(config / "service.json")
    read_balances(config / "balances.json")
    manifest = config / "journals.json"
    with service_ownership(state), execution_ownership() as held:
        if fresh:
            paths = json.loads(manifest.read_text())
            if any(state.iterdir()) or paths != {k: str(state / (k + ".sqlite3")) for k in NetSwapJournal.LEGACY}:
                raise SetupError("Unexpected state or journal paths. Inspect history.")
            for path in paths.values():
                Path(path).touch(mode=0o600, exist_ok=False)
            Journal(paths["netswap"])
            Orders(paths["kucoin"], None, None)
            NetSwapJournal(paths)
        if verify_history is None:
            execution_history(manifest)
        else:
            verify_history(config,state,held)



if __name__ == "__main__":
    import sys
    os.umask(0o077)
    if os.geteuid() == 0 or sys.argv[1:] not in (["initialize"], ["verify"]):
        raise SystemExit("Run through the installer as the service account.")
    try:
        provision(BOT, STATE, fresh=sys.argv[1] == "initialize")
    except Exception:
        raise SystemExit("Configuration or journal verification failed. Preserve history and inspect locally.") from None
