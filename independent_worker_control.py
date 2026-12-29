"""Per-Worker cooperative lifecycle within the shared host.

The common price producer and paper inventory remain alive while one Worker
stops/restarts. Acknowledgement follows the cycle boundary, not the command.
Normal execution requires the existing locally approved Normal-capable host.
"""
from pathlib import Path
from threading import Lock
from time import time
from uuid import uuid4
import json
import os
import re

from control_protocol import NETSWAP, QUICKSWAP
from shared_control import read_config
from telemetry_writer import atomic, safe_read

WORKERS=(NETSWAP,QUICKSWAP)
FILE="independent-worker-intent.json"
ACK="independent-worker-state.json"
MODES=("Dry-Run","Normal")


def key(route):
    return QUICKSWAP if route=="ORBS/USDC.e" else NETSWAP


def initial(running=False):
    return {w:dict(mode="Dry-Run",run=running,revision="legacy") for w in WORKERS}


def load(directory,*,owner=0,default=True):
    try:data=read_config(Path(directory)/FILE,private=True,owner=owner)
    except FileNotFoundError:return initial(default)
    if not isinstance(data,dict) or set(data)!=set(WORKERS):raise ValueError("Invalid Worker intent")
    for row in data.values():
        if (not isinstance(row,dict) or set(row)!={"mode","run","revision"} or row["mode"] not in MODES
                or type(row["run"]) is not bool or not isinstance(row["revision"],str)
                or not re.fullmatch(r"[a-f0-9]{32}|legacy",row["revision"])
                ):
            raise ValueError("Invalid independent Worker intent")
    return data


def changed(data,worker,action,mode=None):
    if worker not in WORKERS or action not in ("start","stop","restart","mode"):raise ValueError()
    row=dict(data[worker])
    if action=="mode":
        if row["run"] or mode not in MODES:raise ValueError("Stop the Worker before selecting mode")
        row["mode"]=mode
    elif action=="stop":row["run"]=False
    else:
        row["run"]=True
    row["revision"]=uuid4().hex
    return data|{worker:row}


class Runtime:
    def __init__(self,config,state,routes,*,owner=0,normal_capable=False):
        self.config,self.state,self.owner=Path(config),Path(state),owner
        self.routes=tuple(routes)
        self.normal_capable=normal_capable
        self.recovery_pending=lambda route:False
        self.lock=Lock()
        self.rows={}
        self.invocation=os.getenv("INVOCATION_ID","")

    def desired(self,route):
        try:
            row=load(self.config,owner=self.owner)[key(route)]
            if self.normal_capable and self.recovery_pending(route):
                # Recovery takes precedence over paper mode and a requested stop.
                # A pending record cannot authorize a fresh trade.
                if row["mode"]!="Normal":return row|{"mode":"Normal","run":False}
            if row["mode"]=="Normal" and not self.normal_capable:return row|{"run":False}
            return row
        except Exception:
            # Unknown journal/intent state must not permit paper or real admission.
            return dict(mode="Normal" if self.normal_capable else "Dry-Run",run=False,revision="invalid")

    def enabled(self,route,mode="Dry-Run"):
        row=self.desired(route)
        return row["mode"]==mode and row["run"] is True

    def acknowledge(self,route,row,state):
        # A failed publication cannot veto the other Worker or change trades.
        try:
            with self.lock:
                now=time()
                old=self.rows.get(route,{})
                if old.get("revision")==row["revision"] and old.get("state")==state and 0<=now-old.get("at",0)<10:
                    return
                observed=dict(revision=row["revision"],state=state,at=now)
                self.rows[route]=observed
                atomic(self.state/ACK,dict(invocation=self.invocation,routes=self.rows))
        except (OSError,ValueError,TypeError):pass


def observed(directory,state,worker,invocation,*,owner=0,state_owner=0,routes=None,require_intent=True):
    """Match the exact desired generation and actual host invocation."""
    plan=load(directory,owner=owner)
    row=plan[worker]
    data=safe_read(Path(state)/ACK,state_owner)
    if not isinstance(data,dict) or not isinstance(invocation,str) or not re.fullmatch(r"[a-f0-9]{32}",invocation) or invocation=="0"*32 or data["invocation"]!=invocation:raise ValueError("Different host invocation")
    if routes is None:
        routes=("ORBS/USDC.e",) if worker==QUICKSWAP else ("METIS",)
    states=[]
    for route in routes:
        ack=data["routes"][route]
        if ack["revision"]!=row["revision"] or not 0<=time()-ack["at"]<=120:
            raise ValueError("Worker command not yet acknowledged")
        states.append(ack["state"])
    expected="active" if row["run"] else "inactive"
    if not require_intent:
        if "failed" in states:return "failed"
        if "draining" in states:return "deactivating"
    if not states or any(s!=expected for s in states):raise ValueError("Worker command not yet completed")
    return expected
