"""Fixed read-only host observations. No commands or paths from the browser."""
import os
from pathlib import Path
import stat
import subprocess
import time
from control_protocol import UNITS, STATES
from telemetry_schema import event, EVENTS

SERVICES={**UNITS,"telegram":"metis-telegram.service","telegram_socket":"metis-telegram.socket",
          "dashboard":"web-dashboard.service","control_socket":"bot-dashboard-control.socket"}
PROPS=("LoadState","ActiveState","Result","MainPID","MemoryCurrent","CPUUsageNSec","TasksCurrent","NRestarts","ActiveEnterTimestampMonotonic")
RESULTS=("success","resources","timeout","exit-code","signal","core-dump","watchdog","start-limit-hit","oom-kill","protocol","unknown")

def run(*args):
    return subprocess.run(list(args),capture_output=True,text=True,timeout=3,check=True,env={"PATH":"/usr/bin:/bin","LC_ALL":"C"}).stdout

def unit(key, runner=run):
    if key not in SERVICES:raise ValueError()
    raw=runner("/usr/bin/systemctl","--no-ask-password","--no-pager","show",*("--property="+x for x in PROPS),SERVICES[key])
    fields={}
    for line in raw.splitlines():
        k,sep,v=line.partition("=")
        if not sep or k not in PROPS or k in fields:raise ValueError()
        fields[k]=v
    return fields

def count(value):
    try:
        n=int(value)
        return n if 0<=n<2**53 and n!=18446744073709551615 else None
    except (ValueError,TypeError):return None

def service(key,runner=run,monotonic=time.monotonic):
    row=dict(id=key,state="unknown",result="unknown",pid=None,memory_bytes=None,cpu_ns=None,tasks=None,restarts=None,uptime=None)
    try:
        f=unit(key,runner)
        if f.get("LoadState")!="loaded" or f.get("ActiveState") not in STATES:return row
        row.update(state=f["ActiveState"],result=f.get("Result") if f.get("Result") in RESULTS else "unknown",pid=count(f.get("MainPID")) or None,
          memory_bytes=count(f.get("MemoryCurrent")),cpu_ns=count(f.get("CPUUsageNSec")),tasks=count(f.get("TasksCurrent")),restarts=count(f.get("NRestarts")))
        entered=count(f.get("ActiveEnterTimestampMonotonic"))
        if row["state"]=="active" and entered and monotonic()>=entered/1e6:row["uptime"]=int(monotonic()-entered/1e6)
    except Exception:pass
    return row

def proc_cpu(root):
    line=(root/"stat").read_text().splitlines()[0].split()
    if line[0]!="cpu" or len(line)<9:raise ValueError()
    n=list(map(int,line[1:9]))
    return sum(n),n[3]+n[4]

def proc_net(root):
    rx=tx=0
    for line in (root/"net/dev").read_text().splitlines()[2:]:
        name,values=line.split(":",1)
        if name.strip()=="lo":continue
        n=list(map(int,values.split()))
        rx+=n[0];tx+=n[8]
    return rx,tx

def nullable(fn):
    try:return fn()
    except Exception:return None

def host(root=Path("/proc"),sleep=time.sleep,monotonic=time.monotonic):
    cpu0=nullable(lambda:proc_cpu(root));net0=nullable(lambda:proc_net(root));start=monotonic()
    sleep(.25)
    cpu1=nullable(lambda:proc_cpu(root));net1=nullable(lambda:proc_net(root));elapsed=monotonic()-start
    cpu=None;network=None
    if cpu0 and cpu1:
        total=cpu1[0]-cpu0[0];idle=cpu1[1]-cpu0[1]
        if total>0 and 0<=idle<=total:cpu=round(100*(total-idle)/total,2)
    if net0 and net1 and elapsed>0 and all(a>=b for a,b in zip(net1,net0)):
        network=dict(rx_bytes=net1[0],tx_bytes=net1[1],rx_per_second=round((net1[0]-net0[0])/elapsed,2),tx_per_second=round((net1[1]-net0[1])/elapsed,2),interval=round(elapsed,3))
    def memory():
        fields={}
        for line in (root/"meminfo").read_text().splitlines():
            k,v=line.split(":",1)
            if k in ("MemTotal","MemAvailable","SwapTotal","SwapFree"):
                parts=v.split()
                if len(parts)!=2 or parts[1]!="kB":raise ValueError()
                fields[k]=int(parts[0])*1024
        if not 0<=fields["MemAvailable"]<=fields["MemTotal"] or not 0<=fields["SwapFree"]<=fields["SwapTotal"]:raise ValueError()
        return dict(total=fields["MemTotal"],available=fields["MemAvailable"],swap_total=fields["SwapTotal"],swap_free=fields["SwapFree"])
    return dict(cpu_percent=cpu,memory=nullable(memory),load=nullable(lambda:[float(x) for x in (root/"loadavg").read_text().split()[:3]]),
                uptime=nullable(lambda:int(float((root/"uptime").read_text().split()[0]))),network=network)

def disk(path):
    def read():
        s=os.statvfs(path);return dict(total=s.f_blocks*s.f_frsize,free=s.f_bfree*s.f_frsize,available=s.f_bavail*s.f_frsize)
    return nullable(read)

def journal(path):
    def read():
        s=path.lstat()
        if not stat.S_ISREG(s.st_mode):raise ValueError()
        return dict(bytes=s.st_size,modified_at=s.st_mtime)
    return nullable(read)

def snapshot(*,clock=time.time,runner=run,host_read=host,read=None):
    if read is None:
        from telemetry_reader import read_worker
        read=read_worker
    h=host_read();host_at=clock();rows=[service(k,runner)|{"observed_at":clock()} for k in SERVICES]
    errors=[];coverage=[]
    for w in UNITS:
        try:
            from telemetry_writer import FILE,MAX_EVENTS
            d=read(w,FILE)
            if d["worker_id"]!=w or d["schema_version"]!=1 or not isinstance(d["events"],list) or len(d["events"])>MAX_EVENTS:raise ValueError()
            e=[event(x) for x in d["events"]];coverage.append(w)
            errors.extend(x|{"worker":w} for x in e if EVENTS[x["code"]][0] in ("WARNING","ERROR"))
        except Exception:pass
    sync=nullable(lambda:runner("/usr/bin/timedatectl","show","--property=NTPSynchronized","--value").strip())
    return dict(result="success",at=clock(),host_at=host_at,host=h,disks={"root":disk("/"),"bot_state":disk("/var/lib/metis-bot")},
               services=rows,databases={"paper":journal(Path("/var/lib/metis-bot/paper.sqlite3")),"normal":journal(Path("/var/lib/metis-bot/kucoin.sqlite3")),
                          "quickswap":journal(Path("/var/lib/metis-bot/quickswap.sqlite3"))},
               clock_sync=True if sync=="yes" else False if sync=="no" else None,
               errors=sorted(errors,key=lambda e:e["at"],reverse=True)[:20],log_sources=coverage)
