"""Bounded root-owned catalog shared by web broker and local maintenance CLI."""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import stat
from tempfile import NamedTemporaryFile
import time
from uuid import uuid4
from maintenance_schema import catalog,empty,revision,target,hash64,LIMIT

DIRECTORY=Path("/var/lib/bot-dashboard-maintenance")
OPS=("maintenance_get","maintenance_request","maintenance_cancel")

def checked_dir(path,owner):
    s=path.lstat()
    if not stat.S_ISDIR(s.st_mode) or s.st_uid!=owner or s.st_mode&0o077:raise PermissionError()

def atomic(path,data):
    with NamedTemporaryFile("w",dir=path.parent,delete=False) as out:
        p=Path(out.name)
        try:
            os.fchmod(out.fileno(),0o600);json.dump(data,out,allow_nan=False,separators=(",",":"));out.flush();os.fsync(out.fileno())
            os.replace(p,path)
            fd=os.open(path.parent,os.O_DIRECTORY|os.O_RDONLY)
            try:os.fsync(fd)
            finally:os.close(fd)
        finally:p.unlink(missing_ok=True)

class Queue:
    def __init__(self,directory=DIRECTORY,owner=0,clock=time.time):
        self.directory,self.owner,self.clock=directory,owner,clock
    @contextmanager
    def lock(self):
        checked_dir(self.directory,self.owner)
        fd=os.open(self.directory/"lock",os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
        with os.fdopen(fd,"r+") as f:
            s=os.fstat(f.fileno())
            if not stat.S_ISREG(s.st_mode) or s.st_uid!=self.owner or s.st_mode&0o077 or s.st_nlink!=1:raise PermissionError()
            fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB);yield
    def read(self):
        checked_dir(self.directory,self.owner)
        from telemetry_writer import safe_read
        try:return catalog(safe_read(self.directory/"catalog.json",self.owner,maximum=32768))
        except FileNotFoundError:return empty()
    def write(self,c):atomic(self.directory/"catalog.json",catalog(c))
    def dispatch(self,m):
        action=m.get("action")
        try:
            if action=="maintenance_get" and set(m)=={"action"}:
                c=self.read();return dict(result="success",catalog=c,revision=revision(c))
            if action=="maintenance_request" and set(m)=={"action","expected","operation","target"}:
                target(m["operation"],m["target"])
            elif action!="maintenance_cancel" or set(m)!={"action","expected"}:raise ValueError()
            if not hash64(m["expected"]):raise ValueError()
            with self.lock():
                c=self.read()
                if revision(c)!=m["expected"]:return {"result":"denied"}
                pending=next((x for x in c["jobs"] if x["state"] in ("pending","running")),None)
                if action=="maintenance_cancel":
                    if not pending or pending["state"]!="pending":return {"result":"denied"}
                    pending.update(state="cancelled",updated_at=max(pending["at"],self.clock()));self.write(c);return {"result":"success"}
                if pending:return {"result":"busy"}
                op,v=m["operation"],m["target"]
                if op in ("activate","rollback"):
                    r=next((r for r in c["releases"] if r["sha"]==v),None)
                    if not r or any(x!="pass" for x in r["tests"].values()) or v==c["active"] or op=="rollback" and v!=c["previous"]:return {"result":"denied"}
                if op=="test" and v!=c["upstream"]:return {"result":"denied"}
                if op=="recover" and not any(b["id"]==v and b["verified"] for b in c["backups"]):return {"result":"denied"}
                now=self.clock();j=dict(id=uuid4().hex,action=op,target=v,at=now,state="pending",updated_at=now)
                c["jobs"]=[j,*c["jobs"]][:LIMIT];self.write(c);return {"result":"success","id":j["id"]}
        except BlockingIOError:return {"result":"busy"}
        except (OSError,ValueError,TypeError,KeyError):return {"result":"unavailable"}
