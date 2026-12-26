"""RPC selection between locally provisioned endpoints; no browser-supplied URLs."""
import json
import os
import stat
from pathlib import Path
from control_protocol import UNITS, unique_object

DIRECTORY=Path("/etc/bot-dashboard-workers")
SLOTS=("primary","backup")


def read(worker,kind, directory=DIRECTORY):
    if worker not in UNITS or kind not in ("slot","backup"):raise ValueError("Invalid RPC selection")
    path=directory/f"{worker}.rpc-{kind}.json"
    parent=directory.lstat()
    if not stat.S_ISDIR(parent.st_mode) or parent.st_uid!=0 or parent.st_mode&0o022:
        raise PermissionError("Invalid RPC directory")
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK|os.O_CLOEXEC)
    with os.fdopen(fd,"rb") as stream:
        st=os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=0 or st.st_nlink!=1 or st.st_mode&(0o027 if kind=="backup" else 0o022):
            raise PermissionError("Invalid RPC file")
        raw=stream.read(4097)
    if len(raw)>4096:raise ValueError("Invalid RPC file")
    return json.loads(raw,object_pairs_hook=unique_object)


def slot(worker,directory=DIRECTORY):
    try: data=read(worker,"slot",directory)
    except FileNotFoundError:return "primary"
    if not isinstance(data,dict) or set(data)!={"slot"} or data["slot"] not in SLOTS:
        raise ValueError("Invalid RPC slot")
    return data["slot"]


def backup(worker,directory=DIRECTORY):
    from urllib.parse import urlsplit
    data=read(worker,"backup",directory)
    if not isinstance(data,dict) or set(data)!={"url"} or not isinstance(data["url"],str):raise ValueError("Invalid backup RPC")
    url=data["url"]
    p=urlsplit(url)
    if len(url)>2048 or p.scheme!="https" or not p.hostname or p.username or p.password or p.fragment or any(c.isspace() for c in url):
        raise ValueError("Invalid backup RPC")
    return url


def resolve(worker,primary):
    return backup(worker) if slot(worker)=="backup" else primary()

