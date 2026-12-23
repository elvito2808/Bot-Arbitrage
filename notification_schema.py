"""Public notification preferences and metadata; never credentials or message text."""
import hashlib
import json
import os
from pathlib import Path
import stat
from telemetry_schema import HEX32, HEX64, finite, integer

DIRECTORY=Path("/etc/bot-dashboard-notifications")
RUNTIME=Path("/run/metis-telegram/dashboard-notifications.json")
EVENTS=("trade","opportunity","service","error","recovery")
LEVELS=("INFO","WARNING","ERROR")
DELIVERY=("queued","sent","retrying","suppressed","dropped","expired","unverified","failed")
DEFAULT={"enabled":True,"minimum":"INFO","events":dict.fromkeys(EVENTS,True)}

def policy(data):
    if not isinstance(data,dict) or set(data)!={"enabled","minimum","events"} or type(data["enabled"]) is not bool or data["minimum"] not in LEVELS or not isinstance(data["events"],dict) or set(data["events"])!=set(EVENTS) or any(type(v) is not bool for v in data["events"].values()):raise ValueError("Invalid notification policy")
    return data

def revision(data):
    return hashlib.sha256(json.dumps(policy(data),sort_keys=True,separators=(",",":")).encode()).hexdigest()

def allowed(data,event,level):
    return data["enabled"] and data["events"][event] and LEVELS.index(level)>=LEVELS.index(data["minimum"])

def read_public(path,owner=0):
    parent=path.parent.lstat()
    if not stat.S_ISDIR(parent.st_mode) or parent.st_uid!=owner or parent.st_mode&0o022:raise PermissionError()
    from control_protocol import unique_object
    fd=os.open(path,os.O_NOFOLLOW|os.O_NONBLOCK|os.O_RDONLY)
    with os.fdopen(fd,"rb") as f:
        s=os.fstat(f.fileno())
        if not stat.S_ISREG(s.st_mode) or s.st_uid!=owner or s.st_mode&0o022 or s.st_nlink!=1:raise PermissionError()
        raw=f.read(4097)
    if len(raw)>4096:raise ValueError()
    return json.loads(raw,object_pairs_hook=unique_object,parse_constant=lambda _:(_ for _ in ()).throw(ValueError()))

def load_policy(directory=DIRECTORY,owner=0):
    try:return policy(read_public(directory/"policy.json",owner))
    except FileNotFoundError:return json.loads(json.dumps(DEFAULT))

def test_request(data):
    if not isinstance(data,dict) or set(data)!={"id","at","expires_at"} or not isinstance(data["id"],str) or not HEX32.fullmatch(data["id"]) or not finite(data["at"]) or not finite(data["expires_at"]) or not 0<data["expires_at"]-data["at"]<=120:raise ValueError()
    return data

def history_row(r):
    if not isinstance(r,dict) or set(r)!={"id","event","level","mode","at","updated_at","delivery","attempts"} or not isinstance(r["id"],str) or not HEX32.fullmatch(r["id"]) or r["event"] not in (*EVENTS,"test") or r["level"] not in LEVELS or r["mode"] not in ("Dry-Run","Normal",None) or not finite(r["at"]) or not finite(r["updated_at"]) or r["delivery"] not in DELIVERY or not integer(r["attempts"]):raise ValueError()
    if r["event"]=="test" and r["mode"] is not None:raise ValueError()
    return r
