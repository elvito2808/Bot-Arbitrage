"""Privileged, stopped-only configuration transactions for five fixed scopes.

No raw path or secret is accepted. Existing NetSwap JSON is the source of
truth. Peer files are non-secret, independently consumed on explicit start.
Previous validated values are durably archived before atomic replacement.
"""
from contextlib import contextmanager, ExitStack
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import stat
from tempfile import NamedTemporaryFile
import time

from configuration_schema import (GENERAL, NETSWAP, PEERS, SCOPES, HEX,
                                  fields, effective, validate)
from peer_configuration import PEER_DIR, profile, read_public, make_pair
from lifecycle_lock import LOCK_DIR

NET_PATH = Path("/etc/metis-bot/service.json")
HISTORY = Path("/var/lib/bot-dashboard-config")
MAX_ARCHIVES = 1000
VISIBLE_ARCHIVES = 20


def canonical(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False).encode()


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def identifier(scope,values):
    return digest({"scope":scope,"schema":1,"values":values})


def checked_directory(path,owner,private=False):
    st=path.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid!=owner or st.st_mode & (0o077 if private else 0o022):
        raise PermissionError("Untrusted configuration directory")


def durable_write(path, data, *, mode, gid=None):
    """Replace one file atomically, retaining specified installation metadata."""
    with NamedTemporaryFile("wb",dir=path.parent,delete=False) as tmp:
        candidate=Path(tmp.name)
        try:
            if gid is not None: os.fchown(tmp.fileno(),-1,gid)
            os.fchmod(tmp.fileno(),mode)
            tmp.write(canonical(data)+b"\n")
            tmp.flush()
            os.fsync(tmp.fileno())
            os.replace(candidate,path)
            fd=os.open(path.parent,os.O_DIRECTORY)
            try: os.fsync(fd)
            finally: os.close(fd)
        finally:
            candidate.unlink(missing_ok=True)


class Document:
    def __init__(self,value): self.value=value
    def read_text(self): return canonical(self.value).decode()


def public_net(raw):
    from dex.netswap.service import config
    settings,_=config(Document(raw))
    result={}
    for f in fields(NETSWAP):
        k=f["key"]
        if k.startswith("usdc_") or k.startswith("kucoin_"): continue
        v=getattr(settings,k)
        result[k]=format(v,"f") if isinstance(v,Decimal) else v
    second=settings.usdc
    result.update(usdc_present=second is not None,
                  usdc_enabled=second.enabled if second else False,
                  usdc_amount=format(second.amount,"f") if second else "50",
                  usdc_profit_threshold=format(second.profit_threshold,"f") if second else "0.15")
    for k in ("freshness","slippage","receipt_timeout","timeout","ipv4"):
        v=getattr(settings.kucoin,k)
        result["kucoin_"+k]=format(v,"f") if isinstance(v,Decimal) else v
    return validate(NETSWAP,result)


def net_document(values):
    """Translate only the registered schema; parser revalidation is mandatory."""
    raw={k:v for k,v in values.items() if not k.startswith(("usdc_","kucoin_"))}
    raw["usdc"] = ({k:values["usdc_"+k] for k in ("enabled","amount","profit_threshold")}
                   if values["usdc_present"] else None)
    if not values["usdc_present"] and values["usdc_enabled"]:
        raise ValueError("Enable configured route first")
    raw["kucoin"]={k:values["kucoin_"+k] for k in ("freshness","slippage","receipt_timeout","timeout","ipv4")}
    # Absent route has no persistable custom settings; refuse silent loss.
    if not values["usdc_present"] and (values["usdc_amount"]!="50" or values["usdc_profit_threshold"]!="0.15"):
        raise ValueError("Configure m.USDC route before changing values")
    normalized=public_net(raw)
    if normalized!=values: raise ValueError("Configuration not representable")
    return raw


def fixed_info(scope):
    from configuration_schema import validate_fixed
    if scope==GENERAL:return {}
    if scope==NETSWAP:
        from dex.netswap import config as c
        extra=dict(metis=c.METIS,m_usdt=c.M_USDT,m_usdc=c.M_USDC,default_pair=c.PAIR,
                   usdc_pair=c.USDC_PAIR,gas_oracle=c.GAS_PRICE_ORACLE,native_decimals=18,
                   stable_decimals=6,shanghai_block=c.SHANGHAI_BLOCK)
    elif scope=="cronos_mmfinance_v2":
        from dex.mmfinance import config as c
        extra=dict(init_hash=c.INIT_HASH.hex())
    elif scope=="polygon_quickswap_v2":
        from dex.quickswap import config as c
        extra=dict(init_hash=c.INIT_HASH,prague_block=c.PRAGUE_BLOCK,rio_block=c.RIO_BLOCK,rio_coinbase=c.RIO_COINBASE)
    elif scope=="celo_ubeswap_v2":
        from dex.ubeswap import config as c
        extra=dict(init_hash=c.INIT_HASH)
    else: raise ValueError("Invalid scope")
    return validate_fixed(scope,dict(chain_id=c.CHAIN_ID,router=c.ROUTER,factory=c.FACTORY,**extra))


def lifecycle_metadata(worker, *, net_path=NET_PATH, peer_dir=PEER_DIR, owner=0):
    """Bind lifecycle revision to resolved plan, not just systemd state.

    The token and display symbols are public; no file content or RPC URL
    reaches the status response. Legacy peer defaults are still valid.
    """
    try:
        if worker==NETSWAP:
            values=public_net(read_public(net_path,owner=owner))
            resolved=values
            markets=["METIS/m.USDT"] + (["METIS/m.USDC"] if values["usdc_present"] else [])
        elif worker in PEERS:
            values=profile(worker,peer_dir,owner=owner)
            resolved=effective(worker,values,profile(GENERAL,peer_dir,owner=owner))
            markets=[values["base_symbol"]+"/"+values["quote_symbol"]]
        else:
            raise ValueError("Invalid worker")
        return digest(dict(scope=worker,values=values,effective=resolved)), markets
    except Exception:
        return None,None


@contextmanager
def netswap_guard(mode):
    """Journal and service ownership checks under the F02 shared lifecycle lock."""
    import owner_cli
    from dex.netswap import cli
    from service_setup import STATE
    from execution_journal import service_ownership
    with service_ownership(STATE):
        try:
            owner_cli.require_stopped()
            if (STATE/"running").is_file(): raise PermissionError("Stop required")
            cli.check_transition(mode)
        except Exception:
            raise PermissionError("Stop or reconciliation required") from None
        yield


class SettingsStore:
    def __init__(self,broker,*,net_path=NET_PATH,peer_dir=PEER_DIR,history=HISTORY,
                 owner=0,net_guard=netswap_guard,clock=time.time):
        self.broker=broker
        self.net_path,self.peer_dir,self.history=net_path,peer_dir,history
        self.owner,self.net_guard,self.clock=owner,net_guard,clock

    def _workers(self,scope):
        return PEERS if scope==GENERAL else (scope,)

    @contextmanager
    def _lock(self,scope):
        with ExitStack() as stack:
            for worker in self._workers(scope):
                stack.enter_context(self.broker.locks(LOCK_DIR/(worker+".lock")))
            yield

    def _load(self,scope):
        if scope==NETSWAP:
            raw=read_public(self.net_path,owner=self.owner)
            return public_net(raw), "service.json"
        checked_directory(self.peer_dir,self.owner)
        path=self.peer_dir/(scope+".json")
        return profile(scope,self.peer_dir,owner=self.owner), "profile" if path.exists() else "defaults"

    def _effective(self,scope,values):
        general=self._load(GENERAL)[0] if scope in PEERS else {}
        return effective(scope,values,general)

    def _writable(self,scope):
        for worker in self._workers(scope):
            row=self.broker._snapshot(worker)
            if row["state"] not in ("inactive","failed") or row["pid"] is not None or row["reboot_intent"] is not False:
                return False
            if worker==NETSWAP and row["mode"] not in ("Normal","Dry-Run"):
                return False
        return True

    def _folder(self,scope,create=False):
        checked_directory(self.history,self.owner,private=True)
        path=self.history/scope
        if create and not path.exists():
            path.mkdir(mode=0o700,exist_ok=True)
            fd=os.open(self.history,os.O_DIRECTORY)
            try: os.fsync(fd)
            finally: os.close(fd)
        if path.exists():
            checked_directory(path,self.owner,private=True)
        return path

    def _archive(self,scope,values):
        folder=self._folder(scope,True)
        version=identifier(scope,values)
        path=folder/(version+".json")
        if path.exists():
            self._version(scope,version)
            return
        if sum(1 for _ in folder.iterdir())>=MAX_ARCHIVES:
            raise OSError("Configuration archive limit reached")
        durable_write(path,dict(scope=scope,schema=1,values=values,saved_at=int(self.clock())),mode=0o600)

    def _version(self,scope,version):
        if not isinstance(version,str) or not HEX.fullmatch(version): raise ValueError("Invalid version")
        raw=read_public(self._folder(scope)/(version+".json"),owner=self.owner)
        if set(raw)!={"scope","schema","values","saved_at"} or raw["scope"]!=scope or raw["schema"]!=1:
            raise ValueError("Invalid archived profile")
        if type(raw["saved_at"]) is not int or raw["saved_at"]<0:
            raise ValueError("Invalid archive date")
        values=validate(scope,raw["values"])
        if identifier(scope,values)!=version: raise ValueError("Archive content mismatch")
        return values,raw["saved_at"]

    def _history(self,scope,page=0):
        folder=self._folder(scope)
        if not folder.exists(): return [],0
        rows=[]
        for path in folder.iterdir():
            if path.suffix==".json" and HEX.fullmatch(path.stem):
                # Validate contents, not just filenames. Any corruption fails closed.
                _,saved=self._version(scope,path.stem)
                rows.append(dict(version=path.stem,saved_at=saved))
        rows.sort(key=lambda row:(row["saved_at"],row["version"]),reverse=True)
        return rows[page*VISIBLE_ARCHIVES:(page+1)*VISIBLE_ARCHIVES],len(rows)

    def _view(self,scope,values,source,page=0):
        resolved=self._effective(scope,values)
        writable=self._writable(scope)
        archives,count=self._history(scope,page)
        # Bind inherited defaults so a prior peer edit cannot overwrite a
        # changed general baseline. Content-addressed archive IDs are separate.
        return dict(scope=scope,values=values,effective=resolved,source=source,fixed=fixed_info(scope),
                    revision=digest(dict(scope=scope,values=values,effective=resolved)),
                    version=identifier(scope,values),effective_version=identifier(scope,resolved),
                    history=archives,history_count=count,history_page=page,
                    writable=writable,reason="stopped" if writable else "stop_required")

    def _write(self,scope,current,candidate):
        if scope==NETSWAP:
            if candidate["mode"]!=current["mode"] or candidate["second_leg_retries"]!=0:
                raise ValueError("Mode and recovery policy cannot be edited")
            raw=net_document(candidate)
            with self.net_guard(current["mode"]):
                # No service or boot marker is changed by a write. No start.
                info=self.net_path.lstat()
                self._archive(scope,current)
                durable_write(self.net_path,raw,mode=stat.S_IMODE(info.st_mode),gid=info.st_gid)
        else:
            if scope in PEERS: make_pair(scope,candidate)
            self._archive(scope,current)
            durable_write(self.peer_dir/(scope+".json"),candidate,mode=0o644)

    def dispatch(self,message):
        if not isinstance(message,dict) or message.get("scope") not in SCOPES: raise ValueError("Invalid scope")
        scope,action=message["scope"],message.get("action")
        expected_keys={
            "config_get":{"action","scope"},
            "config_version":{"action","scope","version"},
            "config_save":{"action","scope","expected","values"},
            "config_backup":{"action","scope","expected"},
            "config_restore":{"action","scope","expected","version"},
        }
        if action not in expected_keys or (set(message)!=expected_keys[action] and
            not (action=="config_get" and set(message)==expected_keys[action]|{"page"})):
            raise ValueError("Invalid configuration request")
        page=message.get("page",0)
        if type(page) is not int or not 0<=page<MAX_ARCHIVES//VISIBLE_ARCHIVES:
            raise ValueError("Invalid history page")
        def result(code,config=None,version=None):
            return dict(result=code,config=config,version=version)
        try:
            with self._lock(scope):
                current,source=self._load(scope)
                view=self._view(scope,current,source,page)
                if action=="config_get": return result("success",view)
                if action=="config_version":
                    try:
                        values,_=self._version(scope,message["version"])
                        return result("success",view,values)
                    except (ValueError,FileNotFoundError): return result("invalid",view)
                if message["expected"]!=view["revision"]:
                    return result("denied",view)
                if action=="config_backup":
                    self._archive(scope,current)
                    return result("success",self._view(scope,current,source))
                if not view["writable"]:
                    return result("denied",view)
                try:
                    candidate=(validate(scope,message["values"]) if action=="config_save"
                               else self._version(scope,message["version"])[0])
                    # Revalidate engine cross-field constraints before archiving.
                    if scope==NETSWAP:
                        if candidate["mode"]!=current["mode"]: raise ValueError("Mode change forbidden")
                        net_document(candidate)
                    elif scope in PEERS: make_pair(scope,candidate)
                except (ValueError,TypeError,ArithmeticError,FileNotFoundError):
                    return result("invalid",view)
                if current!=candidate:
                    try:
                        self._write(scope,current,candidate)
                    except (PermissionError,BlockingIOError):
                        return result("denied")
                    except Exception:
                        # Commit may already have occurred: do not retry.
                        return result("unverified")
                observed,source=self._load(scope)
                after=self._view(scope,observed,source)
                return result("success" if observed==candidate else "unverified",after)
        except BlockingIOError: return result("busy")
        except Exception: return result("unavailable")
