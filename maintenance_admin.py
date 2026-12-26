"""Local root-only execution of approved dashboard maintenance requests.

No background installer. Explicit confirmation of the exact request ID is
required for every job, and active-unit checks precede private backup/switch.
"""
import argparse
import os
import time
from maintenance_queue import Queue
from maintenance_schema import LIMIT,ident
from maintenance_vault import Vault
from release_manager import Releases,upstream,installed_guard

class Admin:
    def __init__(self,queue=None,vault=None,releases=None,guard=installed_guard,check=upstream,clock=time.time):
        self.queue=queue or Queue();self.vault=vault or Vault();self.releases=releases or Releases();self.guard,self.check,self.clock=guard,check,clock
    def execute(self,identity,confirmation):
        if not ident(identity) or confirmation!=identity:raise PermissionError("Exact local confirmation required")
        with self.queue.lock():
            c=self.queue.read();j=next((x for x in c["jobs"] if x["id"]==identity and x["state"]=="pending"),None)
            if j is None:raise PermissionError("No matching pending request")
            j.update(state="running",updated_at=max(j["at"],self.clock()));self.queue.write(c)
            try:
                action,v=j["action"],j["target"]
                if action=="check":
                    c.update(upstream=self.check(),checked_at=self.clock())
                elif action=="test":
                    if v!=c["upstream"]:raise PermissionError()
                    r=self.releases.test(v);c["releases"]=[r,*[x for x in c["releases"] if x["sha"]!=v]][:LIMIT]
                    if any(x!="pass" for x in r["tests"].values()):raise RuntimeError("Test gate failed")
                elif action=="backup":
                    with self.guard():b=self.vault.create()
                    c["backups"]=[b,*c["backups"]][:LIMIT]
                elif action=="recover":
                    b=next(x for x in c["backups"] if x["id"]==v and x["verified"])
                    b["recovered_at"]=self.vault.recover(v)
                elif action in ("activate","rollback"):
                    if action=="rollback" and v!=c["previous"]:raise PermissionError()
                    r=next(x for x in c["releases"] if x["sha"]==v)
                    def backup():
                        b=self.vault.create();c["backups"]=[b,*c["backups"]][:LIMIT]
                        # Persist backup evidence before any pointer mutation.
                        self.queue.write(c);return b
                    old=c["active"];self.releases.switch(v,r,old,backup)
                    c.update(active=v,previous=old)
                else:raise ValueError()
                result="success"
            except PermissionError:result="denied"
            except Exception:result="unverified" if j["action"] in ("activate","rollback") else "failed"
            j.update(state=result,updated_at=max(j["at"],self.clock()));self.queue.write(c)
            return result
    def reconcile(self,identity,confirmation):
        # Explicit recovery of a crashed job. No retries, no pointer writes.
        if not ident(identity) or confirmation!=identity:raise PermissionError()
        with self.queue.lock():
            c=self.queue.read();j=next((x for x in c["jobs"] if x["id"]==identity and x["state"] in ("running","unverified")),None)
            if not j:raise PermissionError()
            if j["action"] in ("activate","rollback"):
                active=self.releases.active()
                if active not in (c["active"],j["target"]):raise PermissionError()
                if active!=c["active"]:c.update(previous=c["active"],active=active)
            j.update(state="unverified",updated_at=max(j["at"],self.clock()));self.queue.write(c)

def main():
    if os.geteuid()!=0:raise SystemExit("Local root owner required")
    os.umask(0o077)
    parser=argparse.ArgumentParser(description="Review and execute fixed dashboard maintenance request")
    parser.add_argument("operation",choices=["list","execute","reconcile"])
    parser.add_argument("id",nargs="?");parser.add_argument("--confirm")
    args=parser.parse_args();admin=Admin()
    try:
        if args.operation=="list":
            import json
            print(json.dumps(admin.queue.read(),indent=2));return
        if not args.id or not args.confirm:raise PermissionError()
        if args.operation=="reconcile":admin.reconcile(args.id,args.confirm);print("Reconciled metadata; outcome unverified.");return
        result=admin.execute(args.id,args.confirm);print("Maintenance outcome:",result)
        if result!="success":raise SystemExit(1)
    except Exception:raise SystemExit("Maintenance unavailable or confirmation denied; inspect local state before retry.") from None
if __name__=="__main__":main()
