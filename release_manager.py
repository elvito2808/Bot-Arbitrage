"""Owner-local reviewed release slots, isolated test gate and atomic code switch."""
from contextlib import contextmanager, ExitStack
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import time
from uuid import uuid4
from maintenance_schema import SHA,sha,BRANCH,REPOSITORY,STEPS
from maintenance_vault import digest,fsync_dir
from control_protocol import UNITS

ROOT=Path("/opt/bot-arbitrage-releases")
# The sole previously deployed F08 release is eligible for a code rollback
# after the F11 main migration. Do not accept arbitrary old-branch manifests.
LEGACY_F08="b8617b8eb630084e3888a71baf66b2894f7f028a"
MAX_FILES=250000
MAX_BYTES=16*1024**3
UNITS_IDLE=(*UNITS.values(),"metis-resume.service","metis-telegram.service","metis-telegram.socket",
            "web-dashboard.service","bot-dashboard-control.socket",*("bot-rpc-probe@"+w+".service" for w in UNITS))

def checked(path,owner):
    s=path.lstat()
    if not stat.S_ISDIR(s.st_mode) or s.st_uid!=owner or s.st_mode&0o022:raise PermissionError("Untrusted release directory")

def fixed_run(args,*,timeout=60):
    return subprocess.run(args,capture_output=True,text=True,check=True,timeout=timeout,
        env={"PATH":"/usr/bin:/bin","HOME":"/nonexistent","LC_ALL":"C","GIT_CONFIG_NOSYSTEM":"1","GIT_CONFIG_GLOBAL":"/dev/null","GIT_TERMINAL_PROMPT":"0"}).stdout

def upstream(run=fixed_run):
    line=run(["/usr/bin/git","-c","credential.helper=","ls-remote","--heads",REPOSITORY+".git","refs/heads/"+BRANCH],timeout=45).strip().split()
    if len(line)!=2 or not sha(line[0]) or line[1]!="refs/heads/"+BRANCH:raise ValueError("Unverified upstream")
    return line[0]

def installed_guard():
    """Local only. Never stops or starts a service or changes boot intent."""
    @contextmanager
    def guard():
        from lifecycle_lock import lifecycle_lock,LOCK_DIR
        from settings_store import netswap_guard
        from dex.netswap.cli import config,CONFIG
        with ExitStack() as stack:
            for w in UNITS:stack.enter_context(lifecycle_lock(LOCK_DIR/(w+".lock")))
            mode=config(CONFIG)[0].mode
            stack.enter_context(netswap_guard(mode))
            for unit in UNITS_IDLE:
                raw=fixed_run(["/usr/bin/systemctl","--no-ask-password","--no-pager","show","--property=LoadState","--property=ActiveState","--property=Job",unit],timeout=5)
                fields=dict(line.split("=",1) for line in raw.splitlines())
                if fields.get("LoadState")!="loaded" or fields.get("ActiveState")!="inactive" or fields.get("Job") not in ("","0"):raise PermissionError("All managed units must be inactive with no queued job")
            yield
    return guard()

def inventory(path,owner):
    checked(path,owner);out={};total=0
    for d,dirs,files in os.walk(path,followlinks=False):
        for name in sorted(dirs+files):
            f=Path(d)/name;key=f.relative_to(path).as_posix();s=f.lstat()
            if name in (".git",".env","credentials","rpc.local.toml","readonly.env","metis-signing-key","kucoin-order","kucoin-uid"):raise ValueError("Private file in release")
            if s.st_uid!=owner or len(out)>=MAX_FILES:raise PermissionError("Untrusted release")
            if stat.S_ISLNK(s.st_mode):
                resolved=f.resolve(strict=True)
                # Virtualenv interpreters can reference only installed root-owned Python.
                system_python=resolved.parent==Path("/usr/bin") and resolved.name in ("python3","python3.11","python3.12","python3.13")
                if not resolved.is_relative_to(path) and not system_python:raise ValueError("External release link")
                if system_python and (resolved.stat().st_uid!=0 or resolved.stat().st_mode&0o022):raise PermissionError()
                out[key]=["link",os.readlink(f)]
                if name in dirs:dirs.remove(name)
            elif stat.S_ISDIR(s.st_mode):
                if s.st_mode&0o022:raise PermissionError()
                out[key]=["dir",stat.S_IMODE(s.st_mode)]
            elif stat.S_ISREG(s.st_mode):
                if s.st_mode&0o6022 or s.st_nlink!=1:raise PermissionError("Writable/linked release file")
                total+=s.st_size
                if total>MAX_BYTES:raise ValueError("Release too large")
                out[key]=["file",stat.S_IMODE(s.st_mode),s.st_size,digest(f)]
            else:raise ValueError("Special release file")
    return out

def fingerprint(path,owner):
    items=inventory(path,owner)
    required=("bot/.venv/bin/python","web/.venv/bin/python","web/.web-venv/bin/python","web/tools/run_offline_tests.py","web/web/tests/run_offline.py","web/web/frontend/dist/index.html","web/web/frontend/package-lock.json","bot/metis_service.py","web/worker_broker.py","release.json")
    if any(v not in items for v in required):raise ValueError("Incomplete prepared release")
    manifest=json.loads((path/"release.json").read_text())
    expected={"sha":path.name,"branch":BRANCH}
    legacy={"sha":LEGACY_F08,"branch":"feature/web-admin-dashboard"}
    if manifest!=expected and not (path.name==LEGACY_F08 and manifest==legacy):
        raise ValueError("Release identity mismatch")
    # Runtime engine code must be identical to the tested checkout.
    for key,value in items.items():
        if not key.startswith("bot/") or value[0]!="file":continue
        rel=key[4:]
        if rel.endswith(".py") or rel.endswith(".json") or rel=="requirements.txt":
            if rel.startswith(".venv/"):continue
            if items.get("web/"+rel)!=value:raise ValueError("Engine source differs from tested checkout")
    for key,value in items.items():
        if key.startswith("web/") and value[0]=="file":
            rel=key[4:]
            if rel.endswith(".py") and ("/" not in rel or rel.startswith(("dex/","kucoin/","tools/"))) or rel.startswith("dex/") and rel.endswith(".json") or rel=="requirements.txt":
                if items.get("bot/"+rel)!=value:raise ValueError("Missing runtime source")
    return hashlib.sha256(json.dumps(items,sort_keys=True,separators=(",",":")).encode()).hexdigest()

BUILD_CHECK="""import pathlib,shutil,subprocess,tempfile,sys
source=pathlib.Path(sys.argv[1]).resolve()
def ignore_output(directory,names):
 # Only the application's own build output/cache; dependency dist directories
 # contain executable code (including Vite's CLI) and must remain intact.
 return set(names)&{'dist','.vite'} if pathlib.Path(directory)==source else ()
with tempfile.TemporaryDirectory() as d:
 p=pathlib.Path(d)/'frontend'
 shutil.copytree(source,p,symlinks=True,ignore=ignore_output)
 subprocess.run(['/usr/bin/npm','run','build'],cwd=p,check=True)
 def files(root):
  return {x.relative_to(root).as_posix():x.read_bytes() for x in root.rglob('*') if x.is_file()}
 if not (p/'dist'/'index.html').is_file() or files(p/'dist')!=files(source/'dist'):raise SystemExit('Build mismatch')"""

def sandbox(command,cwd):
    # Test candidate as a dedicated account; no production credentials, network or root.
    # Fixed executable/argv built by this module; stdout/stderr never enter web metadata.
    args=["/usr/bin/systemd-run","--wait","--collect","--quiet","--pipe",
          "--property=User=bot-release-test","--property=Group=bot-release-test",
          "--property=PrivateNetwork=yes","--property=RestrictAddressFamilies=AF_UNIX",
          "--property=IPAddressDeny=any","--property=ProtectSystem=strict","--property=ProtectHome=yes",
          "--property=PrivateTmp=yes","--property=PrivateDevices=yes","--property=NoNewPrivileges=yes",
          "--property=CapabilityBoundingSet=","--property=ProtectProc=invisible",
          "--property=InaccessiblePaths=-/etc/metis-bot -/etc/metis-telegram -/etc/bot-dashboard-workers -/etc/bot-dashboard-notifications -/var/lib/metis-bot -/var/lib/metis-telegram -/var/lib/bot-dashboard -/var/lib/bot-release-vault -/var/lib/bot-dashboard-maintenance -/run/metis-lifecycle -/run/bot-arbitrage -/run/metis-telegram -/run/metis-events.sock -/run/bot-dashboard-control -/run/credentials -/run/dbus -/run/systemd/private -/opt/metis-bot -/opt/bot-arbitrage-web",
          "--property=ProtectKernelTunables=yes","--property=ProtectKernelModules=yes","--property=ProtectControlGroups=yes","--property=RestrictSUIDSGID=yes","--property=TasksMax=256","--property=MemoryMax=3G","--property=RuntimeMaxSec=900","--setenv=PYTHONDONTWRITEBYTECODE=1","--setenv=HOME=/tmp","--setenv=PATH=/usr/bin:/bin",
          "--working-directory="+str(cwd),"--",*map(str,command)]
    subprocess.run(args,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True,timeout=930,env={"PATH":"/usr/bin:/bin","LC_ALL":"C"})

def require_history_compatible(candidate, state):
    """Refuse a code-only downgrade that would reset integrated history."""
    from shared_control import paper_bound, journal_binding, SHARED_HISTORY_VERSION
    import ast
    if not (paper_bound(state) or journal_binding(state)[0] is not None):
        return
    try:
        # Inspect the sealed candidate; never import/execute its code here.
        for part in ("bot","web"):
            tree=ast.parse((candidate/part/"shared_control.py").read_text())
            markers=[n.value for n in tree.body if isinstance(n,ast.Assign)
                     and any(isinstance(t,ast.Name) and t.id=="SHARED_HISTORY_VERSION" for t in n.targets)]
            if (len(markers)!=1 or not isinstance(markers[0],ast.Constant)
                    or type(markers[0].value) is not int or markers[0].value!=SHARED_HISTORY_VERSION):
                raise ValueError("Incompatible history")
    except (OSError,SyntaxError,ValueError):
        raise PermissionError("Integrated history requires a compatible reviewed release; code-only downgrade denied") from None


class Releases:
    def __init__(self,root=ROOT,owner=0,clock=time.time,runner=sandbox,guard=installed_guard,layout=None,
                 state=Path("/var/lib/metis-bot")):
        self.root,self.owner,self.clock,self.runner,self.guard=root,owner,clock,runner,guard
        self.layout=layout or self.installed_layout
        self.state=state
    def slot(self,v):
        if not sha(v):raise ValueError()
        checked(self.root,self.owner);checked(self.root/"versions",self.owner)
        p=self.root/"versions"/v;checked(p,self.owner);return p
    def active(self):
        p=self.root/"current"
        try:
            if not stat.S_ISLNK(p.lstat().st_mode):raise ValueError("Untrusted active release")
            raw=os.readlink(p)
        except FileNotFoundError:return None
        if not raw.startswith("versions/") or not sha(raw.removeprefix("versions/")):raise ValueError()
        v=raw.removeprefix("versions/");self.slot(v);return v
    def installed_layout(self):
        # F09 provisions these two separately isolated aliases; refuse legacy in-place installation.
        for alias,part in ((Path("/opt/metis-bot"),"bot"),(Path("/opt/bot-arbitrage-web"),"web")):
            if not alias.is_symlink() or alias.lstat().st_uid!=self.owner or os.readlink(alias)!=str(self.root/"current"/part):raise PermissionError("Release layout not provisioned")
    def test(self,v):
        p=self.slot(v);before=fingerprint(p,self.owner);w=p/"web";b=p/"bot";tests=dict.fromkeys(STEPS,"not_run")
        core=lambda py:[py,"-EsB",w/"tools/run_offline_tests.py"]
        checks={"core":[core(b/".venv/bin/python"),core(w/".venv/bin/python")],
            "web":[[w/".web-venv/bin/python","-EsB",w/"web/tests/run_offline.py"]],
            "core_dependencies":[[b/".venv/bin/python","-Im","pip","check"],[w/".venv/bin/python","-Im","pip","check"]],
            "web_dependencies":[[w/".web-venv/bin/python","-Im","pip","check"]],
            "frontend":[["/usr/bin/python3","-I","-B","-c",BUILD_CHECK,w/"web/frontend"]]}
        for k,commands in checks.items():
            try:
                for command in commands:self.runner(command,w)
                tests[k]="pass"
            except Exception:
                tests[k]="fail";break
        if fingerprint(p,self.owner)!=before:raise ValueError("Release changed during tests")
        return dict(sha=v,at=self.clock(),fingerprint=before,tests=tests)
    def switch(self,v,record,expected,backup):
        if record["sha"]!=v or set(record["tests"])!=set(STEPS) or any(x!="pass" for x in record["tests"].values()):raise PermissionError("Test gate required")
        p=self.slot(v);self.layout()
        with self.guard():
            # Recheck after guard, then always create verified backup before code-only switch.
            if self.active()!=expected or v==expected or fingerprint(p,self.owner)!=record["fingerprint"]:raise PermissionError("Release changed")
            require_history_compatible(p,self.state)
            saved=backup()
            if not saved["verified"]:raise PermissionError("Verified backup required")
            link=self.root/(".current-"+uuid4().hex)
            try:
                os.symlink("versions/"+v,link);os.replace(link,self.root/"current");fsync_dir(self.root)
                if self.active()!=v:raise RuntimeError("Switch unverified")
            finally:link.unlink(missing_ok=True)
            return saved
