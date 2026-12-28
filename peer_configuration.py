"""Non-secret, independently consumed read-only peer configuration."""
from decimal import Decimal, localcontext
import json
from pathlib import Path
import stat

from configuration_schema import GENERAL, GENERAL_DEFAULT, PEER_TIMING_DEFAULT, QUICK_DEFAULT, PEERS, atomic_amount, effective, validate, upgrade_public
from control_protocol import unique_object

PEER_DIR = Path("/etc/bot-dashboard-workers")
MAX_FILE = 8192


def read_public(path, *, owner=0):
    """Read exactly one trusted, regular, owner-controlled file (no symlinks)."""
    import os
    info = path.parent.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != owner or info.st_mode & 0o022:
        raise PermissionError("Untrusted configuration directory")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    with os.fdopen(fd,"rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != owner or info.st_mode & 0o022 or info.st_nlink != 1:
            raise PermissionError("Untrusted configuration")
        raw = stream.read(MAX_FILE+1)
    if len(raw)>MAX_FILE: raise ValueError("Configuration too large")
    return json.loads(raw,object_pairs_hook=unique_object,parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Invalid JSON number")))


def default_profile(scope):
    if scope == GENERAL: return GENERAL_DEFAULT.copy()
    if scope == "cronos_mmfinance_v2":
        from dex.mmfinance.config import PAIR as p
        a,bd,qd = p.amount_atomic,p.base_decimals,p.quote_decimals
        base,quote=p.base_symbol,p.quote_symbol
        enabled=p.enabled
    elif scope == "polygon_quickswap_v2":
        from dex.quickswap.config import PAIR as p
        a,bd,qd=p.amount,p.base_decimals,p.quote_decimals
        base,quote="ORBS","USDC.e"
        enabled=True
    elif scope == "celo_ubeswap_v2":
        from dex.ubeswap.config import PAIR as p
        return dict(enabled=True,base=p.base,quote=p.quote,pool=p.pool,
                    base_symbol=p.base_symbol,quote_symbol=p.quote_symbol,amount=format(p.amount,"f"),
                    **dict.fromkeys(PEER_TIMING_DEFAULT))
    else: raise ValueError("Invalid peer")
    with localcontext() as ctx:
        ctx.prec=80
        amount=format(Decimal(a).scaleb(-bd),"f")
    return dict(enabled=enabled,base=p.base,quote=p.quote,pool=p.pool,base_symbol=base,quote_symbol=quote,
                amount=amount,base_decimals=bd,quote_decimals=qd,**dict.fromkeys(PEER_TIMING_DEFAULT),
                **(QUICK_DEFAULT if scope=="polygon_quickswap_v2" else {}))


def profile(scope, directory=PEER_DIR, *, owner=0):
    if scope not in (GENERAL,*PEERS): raise ValueError("Invalid peer scope")
    try:
        # Even defaults require trusted directory if it exists. F02 legacy startup
        # without the directory retains original configured constants.
        raw=read_public(directory/(scope+".json"),owner=owner)
    except FileNotFoundError:
        raw=default_profile(scope)
    return validate(scope,upgrade_public(scope,raw))


def runtime(worker, directory=PEER_DIR, *, owner=0):
    if worker not in PEERS: raise ValueError("Invalid peer")
    return effective(worker,profile(worker,directory,owner=owner),profile(GENERAL,directory,owner=owner))


def make_pair(worker, settings):
    p=settings
    if worker=="cronos_mmfinance_v2":
        from dex.mmfinance.config import Pair
        return Pair(p["base"],p["quote"],p["pool"],p["base_symbol"],p["quote_symbol"],
                    p["base_decimals"],p["quote_decimals"],atomic_amount(p["amount"],p["base_decimals"]),p["enabled"])
    if worker=="polygon_quickswap_v2":
        from dex.quickswap.config import Pair
        return Pair(p["base"],p["quote"],p["pool"],p["base_decimals"],p["quote_decimals"],
                    atomic_amount(p["amount"],p["base_decimals"]))
    if worker=="celo_ubeswap_v2":
        from dex.ubeswap.config import Pair, ROUTER, FACTORY
        if len({p["base"],p["quote"],p["pool"],ROUTER,FACTORY})!=5:
            raise ValueError("Invalid Ubeswap contracts")
        return Pair(p["base"],p["quote"],p["pool"],p["base_symbol"],p["quote_symbol"],Decimal(p["amount"]))
    raise ValueError("Invalid peer")
