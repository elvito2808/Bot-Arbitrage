"""Non-secret shared-mode selection and stopped-only safeguards.

Safe for legacy owner CLI import: deliberately no DEX adapters, credentials or
write operations. The managed service performs the full journal/market checks.
"""
from pathlib import Path
import json
import os
import sqlite3
import stat
from contextlib import closing

from configuration_schema import GENERAL, QUICKSWAP, upgrade_public, validate, effective
from control_protocol import unique_object

GENERAL_PATH=Path("/etc/bot-dashboard-workers/general.json")
STATE=Path("/var/lib/metis-bot")
# Reviewed releases declaring this version preserve the integrated ledger.
SHARED_HISTORY_VERSION=1


def read_config(path,*,owner=0,private=False):
    path=Path(path)
    parent=path.parent.lstat()
    if not stat.S_ISDIR(parent.st_mode) or parent.st_uid!=owner or parent.st_mode&0o022:
        raise PermissionError("Untrusted shared configuration directory")
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK|os.O_CLOEXEC)
    with os.fdopen(fd,"rb") as stream:
        info=os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid!=owner or info.st_nlink!=1
                or info.st_mode&(0o027 if private else 0o022)):
            raise PermissionError("Untrusted shared configuration record")
        raw=stream.read(32769)
    if len(raw)>32768:raise ValueError("Shared configuration too large")
    return json.loads(raw,object_pairs_hook=unique_object,parse_constant=lambda _:(_ for _ in ()).throw(ValueError()))


def selected(path=None,*,owner=0):
    path=GENERAL_PATH if path is None else Path(path)
    try:values=read_config(path,owner=owner)
    except FileNotFoundError:return False
    return validate(GENERAL,upgrade_public(GENERAL,values))["shared_execution"]


def journal_binding(state=STATE):
    """Read the fixed local journal only, not a path supplied by a web caller.

    This is a conservative stopped-only gate, never proof of settlement. The
    dedicated service checks full linkage and exact account at startup.
    """
    path=Path(state)/"kucoin.sqlite3"
    if not path.exists():return None,False
    info=path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or info.st_mode&0o077:
        raise ValueError("Untrusted shared execution history")
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True,timeout=1)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        if db.execute("PRAGMA quick_check").fetchone()[0]!="ok":raise ValueError("Unverified history")
        has=lambda table:db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone()
        pending=bool(has("arb_trades") and db.execute("SELECT 1 FROM arb_trades WHERE state NOT IN "
            "('COMPLETE','FIRST_FAILED','ABORTED','FAILED','INCOMPLETE_FINAL') LIMIT 1").fetchone())
        uid=None
        if has("arb_shared_account"):
            rows=db.execute("SELECT account FROM arb_shared_account WHERE singleton=1").fetchall()
            if len(rows)!=1:raise ValueError("Invalid shared account binding")
            uid=rows[0][0]
        return uid,pending


def stopped_history(state=STATE):
    if journal_binding(state)[1]:
        raise PermissionError("Unresolved shared trade requires exact-identity recovery")


def dry_preflight(config_dir,state):
    """Owner CLI gate; no secret access and no mutation."""
    stopped_history(state)
    from decimal import Decimal
    quick=effective(QUICKSWAP,read_profile(QUICKSWAP,GENERAL_PATH.parent),read_profile(GENERAL,GENERAL_PATH.parent))
    if any(Decimal(quick[k])<=0 for k in ("qs_profit_threshold","qs_fee_cap")):
        raise ValueError("Explicit shared paper profit and POL fee cap required")
    from shared_workers import paper_inventory
    return paper_inventory(read_config(Path(config_dir)/"shared-balances.json",private=True))


def verify_peer_stopped():
    """Read-only systemd observation; no raw unit name or command input."""
    import subprocess
    data=subprocess.run(["/usr/bin/systemctl","--no-ask-password","--no-pager","show",
        "--property=LoadState","--property=ActiveState","--property=MainPID","--property=UnitFileState",
        "bot-peer@polygon_quickswap_v2.service"],check=True,capture_output=True,text=True,timeout=8,
        env={"PATH":"/usr/bin:/bin","LC_ALL":"C"}).stdout
    fields=dict(line.split("=",1) for line in data.splitlines())
    if (fields.get("LoadState")!="loaded" or fields.get("ActiveState") not in ("inactive","failed")
            or fields.get("MainPID")!="0" or fields.get("UnitFileState")!="disabled"):
        raise PermissionError("Separate QuickSwap peer must be safely stopped and boot disabled")


def normal_preflight(config_dir,state):
    """Require the original local credentials and journal before owner approval.

    Actual authenticated identity and original-wallet checks remain mandatory;
    owner-approved fee/token assumptions need no separate certificate.
    """
    verify_peer_stopped()
    directory=Path(config_dir)
    required=(directory/"credentials"/"profile",
              directory/"credentials"/"polygon-key",Path(state)/"quickswap.sqlite3")
    if any(not p.is_file() for p in required):
        raise ValueError("Shared Normal unavailable: private profiles and journal required")
    uid,pending=journal_binding(state)
    if pending and uid is None:
        raise ValueError("Reconcile legacy Normal history before migration")
    if uid is not None and not selected():
        raise ValueError("Integrated journal requires the shared service")

def normal_identity(config_dir, *, owner=0):
    """Protected identity binding written only during explicit local Normal approval."""
    import re
    value=read_config(Path(config_dir)/"shared-normal-identity.json",private=True,owner=owner)
    if (not isinstance(value,dict) or set(value)!={"account","metis_wallet","polygon_wallet"}
            or not isinstance(value["account"],str) or not re.fullmatch(r"[1-9][0-9]*",value["account"])
            or any(not isinstance(value[k],str) or not re.fullmatch(r"0x[a-f0-9]{40}",value[k])
                   or int(value[k],16)==0 for k in ("metis_wallet","polygon_wallet"))):
        raise ValueError("Invalid shared Normal identity binding")
    return value


def approval_fingerprint(config_dir,mode,peer_dir=None,*,owner=0):
    """Bind explicit group start approval to the exact non-secret plan."""
    import hashlib
    directory=Path(peer_dir) if peer_dir is not None else GENERAL_PATH.parent
    from owner_pricing import record
    values={"mode":mode,"net":read_config(Path(config_dir)/"service.json",private=True,owner=owner),
            "owner_pricing":record()}
    for scope in (GENERAL,QUICKSWAP):
        values[scope]=read_profile(scope,directory,owner=owner)
    for worker in ("metis_netswap",QUICKSWAP):
        try:slot=read_config(directory/(worker+".rpc-slot.json"),owner=owner)
        except FileNotFoundError:slot={"slot":"primary"}
        if not isinstance(slot,dict) or set(slot)!={"slot"} or slot["slot"] not in ("primary","backup"):
            raise ValueError("Invalid shared RPC slot")
        values[worker+"-rpc"]=slot
        if slot["slot"]=="backup":
            values[worker+"-backup"]=read_config(directory/(worker+".rpc-backup.json"),owner=owner,private=True)
    if mode=="Dry-Run":
        values["paper"]=read_config(Path(config_dir)/"shared-balances.json",private=True,owner=owner)
    elif mode=="Normal":
        values["identity"]=normal_identity(config_dir,owner=owner)
    return hashlib.sha256(json.dumps(values,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()


def approved(config_dir,mode,peer_dir=None,*,owner=0):
    """A missing/stale protected approval is never an implicit group start."""
    try:
        # The marker is a JSON string stored by the owner-only CLI/broker.
        return (Path(config_dir)/"approved-mode").read_text().strip()==mode and read_config(
            Path(config_dir)/"shared-approved.json",private=True,owner=owner)==approval_fingerprint(config_dir,mode,peer_dir,owner=owner)
    except Exception:return False


def paper_bound(state=STATE):
    path=Path(state)/"paper.sqlite3"
    if not path.exists():return False
    import stat
    info=path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or info.st_mode&0o077:
        raise ValueError("Untrusted paper history")
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True,timeout=1)) as db:
        raw=db.execute("SELECT balances FROM paper_inventory WHERE id=1").fetchone()
        if raw is None:raise ValueError("Missing paper inventory")
        return "QuickSwap" in json.loads(raw[0])

def read_profile(scope,directory,*,owner=0):
    # Shared mode can only be selected explicitly, with a saved QuickSwap
    # risk profile. No adapter imports or implicit defaults in this gate.
    return validate(scope,upgrade_public(scope,read_config(Path(directory)/(scope+".json"),owner=owner)))
