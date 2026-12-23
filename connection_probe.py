"""Fixed public read probe. Runs in a separate unprivileged unit, never the broker."""
import argparse
import os
from pathlib import Path
import time
from uuid import uuid4
from connection_config import resolve, slot
from control_protocol import UNITS, NETSWAP
from telemetry_schema import CHAIN_IDS, observation, integer, BLOCK_HASH
from telemetry_writer import atomic
from network_read import read_budget


def primary(worker):
    if worker=="metis_netswap":
        from dex.netswap.config import DEFAULT_RPC
        from config import rpc_endpoint
        return rpc_endpoint("metis",DEFAULT_RPC)
    if worker=="celo_ubeswap_v2":
        from dex.ubeswap.config import RPC_URL
        from config import rpc_endpoint
        return rpc_endpoint("celo",RPC_URL)
    if worker=="cronos_mmfinance_v2":
        from dex.mmfinance.config import RPC_URL
        return os.getenv("CRONOS_RPC_URL",RPC_URL)
    if worker=="polygon_quickswap_v2":
        from dex.quickswap.config import RPC_URL
        return RPC_URL
    raise ValueError("Unknown worker")



def probe(worker):
    from rpc import ReadOnlyRpc, quantity
    started=time.time()
    selected=slot(worker)
    rows=[]
    mark=time.monotonic()
    chain=block=None
    reason="probe_failed"
    try:
        rpc=ReadOnlyRpc(resolve(worker,lambda:primary(worker)),timeout=5)
        with read_budget(9):
            chain=quantity(rpc("eth_chainId"))
            if chain!=CHAIN_IDS[worker]:
                reason="wrong_chain"
                raise ValueError()
            head=rpc("eth_getBlockByNumber","latest",False)
            block=quantity(head["number"])
            if not integer(block) or not BLOCK_HASH.fullmatch(head["hash"]):raise ValueError()
        reason="read_ok"
    except Exception as e:
        if str(e).endswith("HTTP 429"):reason="rate_limited"
    rows.append(observation("RPC","success" if reason=="read_ok" else "failed",time.time(),
        latency_ms=(time.monotonic()-mark)*1000, chain_id=chain,block=block,reason=reason,source="provider_probe"))
    if worker==NETSWAP:
        from kucoin.transport import ClassicRest
        from kucoin.config import Settings
        mark=time.monotonic()
        reason="probe_failed"
        try:
            if not integer(ClassicRest(Settings(),credentials=None).request("time")):raise ValueError()
            reason="read_ok"
        except Exception as e:
            if "rate limit" in str(e).lower():reason="rate_limited"
        rows.append(observation("KuCoin","success" if reason=="read_ok" else "failed",time.time(),
            latency_ms=(time.monotonic()-mark)*1000,reason=reason,source="provider_probe"))
    return dict(id=uuid4().hex,worker=worker,slot=selected,started_at=started,completed_at=time.time(),health=rows)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--worker",required=True,choices=UNITS)
    parser.add_argument("--state",required=True,type=Path)
    args=parser.parse_args()
    if os.geteuid()==0:raise SystemExit("Unprivileged probe required")
    try:atomic(args.state/"probe.json",probe(args.worker))
    except Exception:raise SystemExit("Connection probe unavailable") from None


if __name__=="__main__":main()
