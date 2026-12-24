"""Broker F06 fixed operations. The companion retains exclusive token access."""
import fcntl
import json
import os
from pathlib import Path
import pwd
import stat
from tempfile import NamedTemporaryFile
import time
from uuid import uuid4
from notification_schema import DIRECTORY,RUNTIME,load_policy,revision,policy,history_row,test_request,read_public
from telemetry_schema import HEX32,HEX64,finite,integer
from telemetry_writer import safe_read
from system_monitor import unit, snapshot
from control_protocol import STATES

OPS=("notifications_get","notifications_save","notifications_test","system_monitor")

def write(path,data):
    with NamedTemporaryFile("w",dir=path.parent,delete=False) as f:
        temp=Path(f.name)
        try:
            json.dump(data,f,allow_nan=False,separators=(",",":"));f.flush();os.fchmod(f.fileno(),0o644);os.fsync(f.fileno())
            os.replace(temp,path)
            fd=os.open(path.parent,os.O_DIRECTORY|os.O_RDONLY)
            try:os.fsync(fd)
            finally:os.close(fd)
        finally:temp.unlink(missing_ok=True)

class Operations:
    def __init__(self,*,directory=DIRECTORY,owner=0,clock=time.time,unit_read=None,projection=None,monitor=snapshot):
        self.directory,self.owner,self.clock=directory,owner,clock
        self.unit_read=unit_read or (lambda:unit("telegram"))
        # Invocation needs separate fixed property; unit() intentionally has no token data.
        if unit_read is None:
            from system_monitor import run,SERVICES
            self.unit_read=lambda:dict(line.split("=",1) for line in run("/usr/bin/systemctl","--no-ask-password","--no-pager","show","--property=ActiveState","--property=InvocationID",SERVICES["telegram"]).splitlines())
        self.projection=projection or (lambda:safe_read(RUNTIME,pwd.getpwnam("metis-telegram").pw_uid))
        self.monitor=monitor
    def configured(self):
        st=self.directory.lstat()
        if not stat.S_ISDIR(st.st_mode) or st.st_uid!=self.owner or st.st_mode&0o022:raise PermissionError()
        return load_policy(self.directory,self.owner)
    def last_test(self):
        try:return test_request(read_public(self.directory/"test.json",self.owner))
        except FileNotFoundError:return None
    def status(self):
        data=self.configured();now=self.clock();current="unknown";applied=None;history=[];queued=None;observed=None
        try:
            u=self.unit_read()
            if u["ActiveState"] in STATES:current=u["ActiveState"]
            if current=="active":
                p=self.projection();now=self.clock()
                if set(p)!={"invocation","at","revision","queued","history"} or not isinstance(p["invocation"],str) or not HEX32.fullmatch(p["invocation"]) or p["invocation"]!=u["InvocationID"] or not finite(p["at"]) or not 0<=now-p["at"]<=45 or p["revision"] is not None and (not isinstance(p["revision"],str) or not HEX64.fullmatch(p["revision"])) or not integer(p["queued"],1000) or not isinstance(p["history"],list) or len(p["history"])>40:raise ValueError()
                h=[history_row(r) for r in p["history"]]
                if any(r["updated_at"]>now for r in h):raise ValueError()
                applied=p["revision"];history=h;queued=p["queued"];observed=p["at"]
        except Exception:pass
        last=self.last_test();cooldown=0 if last is None else max(0,120-(now-last["at"])) if now>=last["at"] else 120
        return dict(result="success",policy=data,revision=revision(data),state=current,applied=applied,observed_at=observed,server_time=now,
                    queued=queued,history=history,last_test=last,can_test=current=="active" and observed is not None and applied is not None and cooldown==0,cooldown=round(cooldown,2))
    def dispatch(self,m):
        action=m.get("action")
        if action=="system_monitor" and set(m)=={"action"}:return self.monitor()
        if action=="notifications_get" and set(m)=={"action"}:
            try:return self.status()
            except Exception:return {"result":"unavailable"}
        if action not in ("notifications_save","notifications_test") or set(m)!=({"action","expected","policy"} if action=="notifications_save" else {"action","expected"}) or not isinstance(m.get("expected"),str) or not HEX64.fullmatch(m["expected"]):raise ValueError()
        if action=="notifications_save":policy(m["policy"])
        try:
            self.configured()
            fd=os.open(self.directory/"operator.lock",os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
            with os.fdopen(fd,"r+") as lock:
                st=os.fstat(lock.fileno())
                if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1 or st.st_uid!=self.owner or st.st_mode&0o077:raise PermissionError()
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                current=self.status()
                if m["expected"]!=current["revision"]:return {"result":"denied"}
                if action=="notifications_save":
                    write(self.directory/"policy.json",m["policy"])
                    return {"result":"success"} if revision(self.configured())==revision(m["policy"]) else {"result":"unverified"}
                if not current["can_test"]:return {"result":"denied"}
                now=self.clock();request=dict(id=uuid4().hex,at=now,expires_at=now+120)
                write(self.directory/"test.json",request)
                return {"result":"success","id":request["id"]}
        except BlockingIOError:return {"result":"busy"}
        except Exception:return {"result":"unverified"}
