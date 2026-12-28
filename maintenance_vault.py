"""Private, stopped-only data backup and isolated recovery. No live restore."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import stat
import tempfile
import time
from uuid import uuid4
from maintenance_queue import checked_dir,atomic
from maintenance_schema import ident

VAULT=Path("/var/lib/bot-release-vault")
ROOTS=("etc/metis-bot","etc/metis-telegram","etc/bot-dashboard-workers","etc/bot-dashboard-notifications",
       "var/lib/metis-bot","var/lib/metis-telegram","var/lib/bot-dashboard-config","var/lib/bot-dashboard","var/lib/bot-dashboard-maintenance",
       *("var/lib/bot-peer-"+w for w in ("cronos_mmfinance_v2","polygon_quickswap_v2","celo_ubeswap_v2")),
       *("var/lib/bot-probe-"+w for w in ("metis_netswap","cronos_mmfinance_v2","polygon_quickswap_v2","celo_ubeswap_v2")))
FIXED_FILES=tuple("etc/systemd/system/"+name for name in (
    "metis-bot.service","metis-resume.service","metis-telegram.service","metis-telegram.socket",
    "web-dashboard.service","bot-dashboard-control.socket","bot-dashboard-control@.service",
    "bot-peer@.service","bot-rpc-probe@.service","bot-rpc-probe@metis_netswap.service",
    "metis-bot.service.d/telegram.conf","metis-bot.service.d/setup.conf","metis-telegram.service.d/companion.conf"
)) + ("etc/tmpfiles.d/metis-bot.conf","etc/tmpfiles.d/bot-dashboard-config.conf",
      "etc/polkit-1/rules.d/49-metis-telegram.rules","usr/local/bin/metis-bot")
MAX_FILES=20000
MAX_BYTES=8*1024**3

def digest(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):h.update(chunk)
    return h.hexdigest()

def safe_rel(v):
    if not isinstance(v,str) or not v or len(v)>512 or v.startswith("/") or any(x in ("",".","..") for x in v.split("/")) or not (v in FIXED_FILES or any(v==r or v.startswith(r+"/") for r in ROOTS)):raise ValueError()
    return v

def fsync_dir(path):
    fd=os.open(path,os.O_DIRECTORY|os.O_RDONLY)
    try:os.fsync(fd)
    finally:os.close(fd)

def mkdir_private(path):
    if path.exists():return
    mkdir_private(path.parent);path.mkdir(mode=0o700)

def copy_file(source,dest,budget):
    fd=os.open(source,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        before=os.fstat(f.fileno())
        if not stat.S_ISREG(before.st_mode) or before.st_nlink!=1 or before.st_size>budget:raise ValueError("Unsafe or oversized backup")
        mkdir_private(dest.parent)
        h=hashlib.sha256();size=0
        with dest.open("xb") as out:
            os.fchmod(out.fileno(),0o600)
            while chunk:=f.read(1024*1024):
                size+=len(chunk)
                if size>budget:raise ValueError("Backup size limit")
                out.write(chunk);h.update(chunk)
            out.flush();os.fsync(out.fileno())
        after=os.fstat(f.fileno())
        if (before.st_size,before.st_mtime_ns,before.st_ctime_ns)!=(after.st_size,after.st_mtime_ns,after.st_ctime_ns) or size!=before.st_size:raise ValueError("Changed during backup")
        return {"sha256":h.hexdigest(),"bytes":size,"uid":before.st_uid,"gid":before.st_gid,"mode":stat.S_IMODE(before.st_mode)}

def check_databases(root,entries):
    # Check copies only. Never open production journals or re-create old orders.
    for rel in entries:
        if not rel.endswith((".sqlite",".sqlite3",".db")):continue
        source=root/rel
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"db";shutil.copyfile(source,p)
            for suffix in ("-wal","-shm","-journal"):
                if rel+suffix in entries:shutil.copyfile(root/(rel+suffix),Path(str(p)+suffix))
            with closing(sqlite3.connect(p)) as db:
                db.execute("PRAGMA trusted_schema=OFF")
                db.execute("PRAGMA query_only=ON")
                deadline=time.monotonic()+30
                db.set_progress_handler(lambda:int(time.monotonic()>deadline),1000)
                if db.execute("PRAGMA quick_check").fetchall()!=[("ok",)]:raise ValueError("Backup database check failed")

class Vault:
    def __init__(self,directory=VAULT,root=Path("/"),owner=0,clock=time.time):
        self.directory,self.root,self.owner,self.clock=directory,root,owner,clock
    def _root(self):
        checked_dir(self.directory,self.owner)
    def create(self):
        self._root();identity=uuid4().hex;temp=Path(tempfile.mkdtemp(prefix=".backup-",dir=self.directory));entries={};total=0
        try:
            # Standard managed journals only. Refuse an apparently complete
            # backup that would omit a custom or missing execution journal.
            manifest=self.root/"etc/metis-bot/journals.json"
            from notification_schema import read_public
            expected={k:"/var/lib/metis-bot/"+k+".sqlite3" for k in ("netswap","kucoin")}
            if read_public(manifest,self.owner)!=expected:raise ValueError("Nonstandard journal paths")
            for k in expected:
                if not stat.S_ISREG((self.root/expected[k].lstrip("/")).lstat().st_mode):raise ValueError()
            general=self.root/"etc/bot-dashboard-workers/general.json"
            if general.exists():
                from shared_control import selected,journal_binding
                if selected(general,owner=self.owner) and journal_binding(self.root/"var/lib/metis-bot")[0] is not None:
                    polygon=self.root/"var/lib/metis-bot/quickswap.sqlite3"
                    if not stat.S_ISREG(polygon.lstat().st_mode):raise ValueError("Missing shared Polygon journal")
            for rel in ROOTS:
                source=self.root/rel
                try:s=source.lstat()
                except FileNotFoundError:continue
                if not stat.S_ISDIR(s.st_mode):raise ValueError("Unsafe backup root")
                for d,dirs,files in os.walk(source,followlinks=False,onerror=lambda e: (_ for _ in ()).throw(e)):
                    for name in dirs:
                        if not stat.S_ISDIR((Path(d)/name).lstat().st_mode):raise ValueError("Unsafe backup directory")
                    for name in files:
                        f=Path(d)/name;key=safe_rel(f.relative_to(self.root).as_posix())
                        # Boot-intent and ephemeral locks never become recoverable launch directives.
                        if name in ("running","lock") or name.endswith((".lock",".operator.lock")):continue
                        if len(entries)>=MAX_FILES:raise ValueError("Backup count limit")
                        entry=copy_file(f,temp/"data"/key,MAX_BYTES-total);entries[key]=entry;total+=entry["bytes"]
            for key in FIXED_FILES:
                f=self.root/key
                try:f.lstat()
                except FileNotFoundError:continue
                if len(entries)>=MAX_FILES:raise ValueError("Backup count limit")
                entry=copy_file(f,temp/"data"/key,MAX_BYTES-total);entries[key]=entry;total+=entry["bytes"]
            if not {"etc/metis-bot/service.json","etc/metis-bot/journals.json",*(x.lstrip("/") for x in expected.values())}<=set(entries):raise ValueError("Incomplete managed backup")
            check_databases(temp/"data",entries)
            meta=dict(id=identity,at=self.clock(),entries=entries)
            atomic(temp/"manifest.json",meta)
            for d,_,_ in os.walk(temp,topdown=False):fsync_dir(Path(d))
            path=self.directory/identity;os.rename(temp,path);fsync_dir(self.directory)
            return dict(id=identity,at=meta["at"],files=len(entries),bytes=total,verified=True,recovered_at=None)
        finally:
            if temp.exists():shutil.rmtree(temp)
    def validate(self,identity):
        if not ident(identity):raise ValueError()
        self._root();path=self.directory/identity;checked_dir(path,self.owner)
        from telemetry_writer import safe_read
        m=safe_read(path/"manifest.json",self.owner,maximum=16*1024*1024)
        if set(m)!={"id","at","entries"} or m["id"]!=identity or not isinstance(m["entries"],dict) or not 1<=len(m["entries"])<=MAX_FILES:raise ValueError()
        total=0
        for rel,e in m["entries"].items():
            safe_rel(rel);f=path/"data"/rel
            for parent in f.parents:
                if parent==path:break
                checked_dir(parent,self.owner)
            s=f.lstat()
            if not stat.S_ISREG(s.st_mode) or s.st_uid!=self.owner or s.st_mode&0o077 or s.st_nlink!=1 or set(e)!={"sha256","bytes","uid","gid","mode"} or s.st_size!=e["bytes"] or digest(f)!=e["sha256"]:raise ValueError("Backup verification failed")
            total+=s.st_size
            if total>MAX_BYTES:raise ValueError()
        check_databases(path/"data",m["entries"])
        return m
    def recover(self,identity):
        m=self.validate(identity);temp=Path(tempfile.mkdtemp(prefix=".recover-",dir=self.directory))
        dest=self.directory/("recovery-"+identity)
        try:
            for rel,e in m["entries"].items():
                copied=copy_file(self.directory/identity/"data"/rel,temp/"data"/rel,MAX_BYTES)
                if copied["sha256"]!=e["sha256"]:raise ValueError("Recovery mismatch")
            check_databases(temp/"data",m["entries"])
            atomic(temp/"manifest.json",m)
            if dest.exists():raise FileExistsError("Recovery already exists")
            for d,_,_ in os.walk(temp,topdown=False):fsync_dir(Path(d))
            os.rename(temp,dest);fsync_dir(self.directory)
            return self.clock()
        finally:
            if temp.exists():shutil.rmtree(temp)
