"""Private live console using only the installed, fixed log destinations."""
from pathlib import Path
import subprocess

from control_protocol import NETSWAP, QUICKSWAP, UNITS


def command(worker, kind, *, shared, usdc=False, state=Path("/var/lib/metis-bot")):
    if worker not in UNITS or kind not in ("console","trades","errors"):
        raise ValueError("Unknown log selection")
    managed=worker==NETSWAP or worker==QUICKSWAP and shared
    if managed:
        names=("METIS","METIS_USDC") if worker==NETSWAP and usdc else ("METIS",) if worker==NETSWAP else ("QUICKSWAP",)
        filename={"console":"arbitrage_bot.log","trades":"trades.log","errors":"errors.log"}[kind]
        return ["/usr/sbin/runuser","-u","metis-bot","--","/usr/bin/tail","-q","-n","0","-F",
                *(str(state/"logs"/name/filename) for name in names)]
    if kind=="trades":
        return None  # read-only peer does not trade
    return ["/usr/bin/journalctl","--no-pager","-u",UNITS[worker],"-n","0","-f",
            *(["-p","warning"] if kind=="errors" else [])]


def follow(worker,kind,*,shared,usdc=False,run=subprocess.run):
    argv=command(worker,kind,shared=shared,usdc=usdc)
    if argv is None:
        print("Read-only Worker: no arbitrage transactions.")
        return
    print("Live stream: new records only. Press Ctrl+C to return; the Worker stays running.",flush=True)
    try:run(argv,check=True)
    except KeyboardInterrupt:print("\nReturned from live stream.")
    except (OSError,subprocess.CalledProcessError):print("Live stream unavailable. Check the Worker status.")
