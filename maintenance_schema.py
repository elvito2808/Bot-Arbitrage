"""Public maintenance catalog: no credentials, filenames, command text or logs."""
import hashlib
import json
import re
from telemetry_schema import HEX32,HEX64,finite,integer

BRANCH="feature/web-admin-dashboard"
REPOSITORY="https://github.com/elvito2808/Bot-Arbitrage"
SHA=re.compile(r"[a-f0-9]{40}")
ACTIONS=("check","test","backup","recover","activate","rollback")
STEPS=("core","web","core_dependencies","web_dependencies","frontend")
RESULTS=("pending","running","success","failed","denied","unverified","cancelled")
LIMIT=20

def shape(d,keys):
    if not isinstance(d,dict) or set(d)!=set(keys.split()):raise ValueError("Invalid maintenance metadata")
def sha(v):return isinstance(v,str) and SHA.fullmatch(v) is not None
def ident(v):return isinstance(v,str) and HEX32.fullmatch(v) is not None
def hash64(v):return isinstance(v,str) and HEX64.fullmatch(v) is not None
def target(action,v):
    if action not in ACTIONS:raise ValueError()
    if action in ("test","activate","rollback") and sha(v) or action=="recover" and ident(v) or action in ("check","backup") and v is None:return v
    raise ValueError("Invalid maintenance target")
def job(j):
    shape(j,"id action target at state updated_at")
    if not ident(j["id"]) or not finite(j["at"]) or not finite(j["updated_at"]) or j["updated_at"]<j["at"] or j["state"] not in RESULTS:raise ValueError()
    target(j["action"],j["target"]);return j
def release(r):
    shape(r,"sha at fingerprint tests")
    if not sha(r["sha"]) or not finite(r["at"]) or not hash64(r["fingerprint"]):raise ValueError()
    shape(r["tests"]," ".join(STEPS))
    if any(v not in ("pass","fail","not_run") for v in r["tests"].values()):raise ValueError()
    return r
def backup(b):
    shape(b,"id at files bytes verified recovered_at")
    if not ident(b["id"]) or not finite(b["at"]) or not integer(b["files"]) or not integer(b["bytes"]) or type(b["verified"]) is not bool or b["recovered_at"] is not None and not finite(b["recovered_at"]):raise ValueError()
    return b
def catalog(c):
    shape(c,"active previous upstream checked_at releases backups jobs")
    for k in ("active","previous","upstream"):
        if c[k] is not None and not sha(c[k]):raise ValueError()
    if c["checked_at"] is not None and not finite(c["checked_at"]):raise ValueError()
    for k,validate,key in (("releases",release,"sha"),("backups",backup,"id"),("jobs",job,"id")):
        v=c[k]
        if not isinstance(v,list) or len(v)>LIMIT:raise ValueError()
        for row in v:validate(row)
        if len({r[key] for r in v})!=len(v):raise ValueError()
    if sum(j["state"] in ("pending","running") for j in c["jobs"])>1:raise ValueError()
    return c
def revision(c):
    return hashlib.sha256(json.dumps(catalog(c),sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
def empty():
    return dict(active=None,previous=None,upstream=None,checked_at=None,releases=[],backups=[],jobs=[])
