"""Independent read-only quote service; never uses wallet, order or execution locks."""
from contextlib import contextmanager
from decimal import Decimal, localcontext
import argparse
import fcntl
import hashlib
import json
import logging
import math
import os
from pathlib import Path
import re
import signal
import stat
from tempfile import NamedTemporaryFile
from threading import Event
import time
from uuid import uuid4

import telemetry_writer as telemetry
from network_read import read_budget
from rpc import ReadOnlyRpc

PEERS = ("cronos_mmfinance_v2", "polygon_quickswap_v2", "celo_ubeswap_v2")
LOG = logging.getLogger("bot-peer")


def atomic_display(value, decimals):
    with localcontext() as ctx:
        ctx.prec = max(80, decimals + 40)
        return format(Decimal(value).scaleb(-decimals), "f")


def quote_reader(worker, settings=None):
    """Import only selected DEX and call its read-only quote logic."""
    from peer_configuration import runtime, make_pair
    settings = runtime(worker) if settings is None else settings
    pair = make_pair(worker,settings)
    options = dict(timeout=settings["timeout"],ipv4=settings["ipv4"])
    if worker == "cronos_mmfinance_v2":
        from dex.mmfinance.config import RPC_URL
        from dex.mmfinance.worker import qualify
        from connection_config import resolve
        rpc = ReadOnlyRpc(resolve(worker,lambda:os.getenv("CRONOS_RPC_URL", RPC_URL)), **options)

        def read():
            q = qualify(rpc, pair=pair, account=None, validity=settings["validity"])
            # Explicit allowlist; never forward optional calldata/account details.
            return dict(
                block=q["height"], block_hash=q["block_hash"], observed_at=q["received_at"],
                expires_at=q["expires_at"], base=pair.base_symbol, quote=pair.quote_symbol,
                base_decimals=q["base_decimals"], quote_decimals=q["quote_decimals"],
                amount=q["amount"], amount_atomic=q["amount_atomic"],
                reserve_base_atomic=q["reserve_base"], reserve_quote_atomic=q["reserve_quote"],
                fee_bps=q["fee_bps"], buy_cost=q["buy_cost"], sell_revenue=q["sell_revenue"],
                buy_price=q["buy_price"], sell_price=q["sell_price"],
            )
        return read
    if worker == "polygon_quickswap_v2":
        from dex.quickswap.client import QuickSwap
        from dex.quickswap.config import RPC_URL
        from connection_config import resolve
        client = QuickSwap(ReadOnlyRpc(resolve(worker,lambda:RPC_URL), **options),pair=pair,validity=settings["validity"])
        def read():
            return normalize_v2(client.quote(), settings["base_symbol"], settings["quote_symbol"],
                                pair.base_decimals, pair.quote_decimals)
        return read
    if worker == "celo_ubeswap_v2":
        from dex.ubeswap.client import Ubeswap
        from dex.ubeswap.config import celo_endpoint
        client = Ubeswap(ReadOnlyRpc(celo_endpoint(), **options),pair=pair,validity=settings["validity"])
        def read():
            q = client.quote()
            return normalize_v2(q, pair.base_symbol, pair.quote_symbol,
                                q.base_decimals, q.quote_decimals)
        return read
    raise ValueError("Unknown read-only worker")


def normalize_v2(q, base, stable, bd, qd):
    return dict(block=q.block, block_hash=q.anchor, observed_at=q.timestamp,
                expires_at=q.expires, base=base, quote=stable,
                base_decimals=bd, quote_decimals=qd, amount=atomic_display(q.amount, bd),
                amount_atomic=str(q.amount), reserve_base_atomic=str(q.reserve_base),
                reserve_quote_atomic=str(q.reserve_quote), fee_bps=30,
                buy_cost=atomic_display(q.buy, qd), sell_revenue=atomic_display(q.sell, qd),
                buy_price=str(q.buy_price), sell_price=str(q.sell_price))


@contextmanager
def worker_lock(directory):
    """A fixed inode in the service's own private state dir, not the trading lock."""
    info = directory.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise ValueError("Peer state directory must be private")
    fd = os.open(directory / "worker.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW |
                 os.O_NONBLOCK | os.O_CLOEXEC, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_nlink != 1 or info.st_mode & 0o077:
            raise ValueError("Invalid peer lock")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def publish(directory, snapshot):
    """Atomic replacement. Errors propagate rather than silently presenting stale state."""
    with NamedTemporaryFile("w", dir=directory, delete=False, encoding="utf-8") as temp:
        path = Path(temp.name)
        try:
            json.dump(snapshot, temp, allow_nan=False, separators=(",", ":"))
            temp.write("\n")
            temp.flush()
            os.fsync(temp.fileno())
            os.replace(path, directory / "snapshot.json")
            fd = os.open(directory, os.O_DIRECTORY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        finally:
            path.unlink(missing_ok=True)


def run(worker, directory, stop, *, read=None, clock=time.time, interval=5, retry=5,
        budget=15, wait=None, settings=None, publish_telemetry=False):
    if worker not in PEERS or any(type(v) is not int or not 1 <= v <= 300 for v in (interval, retry, budget)):
        raise ValueError("Invalid peer worker settings")
    wait = wait or stop.wait
    run_id = uuid4().hex
    invocation = os.getenv("INVOCATION_ID", "")
    invocation = invocation if re.fullmatch(r"[a-f0-9]{32}", invocation) else None
    sequence = 0
    last_quote = None
    config_version = (hashlib.sha256(json.dumps(dict(scope=worker,schema=1,values=settings),
                      sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
                      if settings is not None else None)

    def snapshot(status, quote=None, reason=None, latency_ms=None, detail=None):
        nonlocal sequence,last_quote
        sequence += 1
        if quote is not None:last_quote=quote
        if status=="stopped" or reason=="disabled":last_quote=None
        publish(directory, dict(schema_version=1, worker_id=worker, mode="Read-only",
            run_id=run_id, invocation_id=invocation, sequence=sequence, published_at=clock(),
            status=status, quote=quote, last_quote=last_quote, reason=reason, configuration_version=config_version, latency_ms=latency_ms))
        code="cycle_ok" if status=="quote" else "quote_failed" if reason=="rate_limited" else reason or status
        details=dict(cycle=sequence,stage="dex_quote",duration_ms=latency_ms) if latency_ms is not None else {}
        if detail:details["detail"]=detail
        telemetry.log(code,quote.get("block") if quote else None,**details)

    with worker_lock(directory):
        if publish_telemetry:telemetry.start(directory,worker)
        snapshot("starting")
        LOG.info("Peer %s starting (read-only)", worker)
        try:
            reader = read
            while not stop.is_set():
                started=time.monotonic()
                try:
                    if settings is not None and not settings["enabled"]:
                        snapshot("unavailable", reason="disabled")
                        wait(interval)
                        continue
                    if reader is None:
                        reader = quote_reader(worker) if settings is None else quote_reader(worker,settings)
                    with read_budget(budget, stop):
                        q = reader()
                    if stop.is_set():
                        break
                    now = clock()
                    for value in (q["observed_at"], q["expires_at"]):
                        if type(value) not in (int, float) or not math.isfinite(value):
                            raise ValueError("Invalid observation time")
                    if not q["observed_at"] <= now < q["expires_at"]:
                        raise ValueError("Expired observation")
                except Exception as error:
                    if stop.is_set():
                        break
                    msg=str(error).lower()
                    detail="rate_limited" if "429" in msg or "rate limit" in msg else "dns" if "dns resolution" in msg else "tls" if "tls verification" in msg else "timeout" if any(w in msg for w in ("timeout","deadline","budget")) else "invalid_response"
                    snapshot("unavailable", reason="rate_limited" if detail=="rate_limited" else "quote_failed",latency_ms=(time.monotonic()-started)*1000,detail=detail)
                    LOG.warning("Peer %s cycle %s stage=dex_quote failure=%s", worker, sequence, detail)
                    wait(retry)
                    continue
                snapshot("quote", quote=q,latency_ms=(time.monotonic()-started)*1000)
                LOG.info("Peer %s cycle %s %s/%s amount=%s buy=%s sell=%s block=%s (read-only; no arbitrage execution)", worker, sequence, q.get("base","?"), q.get("quote","?"), q.get("amount","unavailable"), q.get("buy_price","unavailable"), q.get("sell_price","unavailable"), q.get("block","unavailable"))
                wait(interval)
        finally:
            snapshot("stopped")
            LOG.info("Peer %s stopped", worker)
            if publish_telemetry:telemetry.stop()


def main():
    parser = argparse.ArgumentParser(description="Independent read-only DEX quote service")
    parser.add_argument("--worker", choices=PEERS, required=True)
    parser.add_argument("--state", type=Path, required=True)
    options = parser.parse_args()
    if os.geteuid() == 0:
        parser.exit(1, "Run read-only peer as an unprivileged service account.\n")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    stop = Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    try:
        from peer_configuration import runtime
        from shared_control import selected
        if options.worker=="polygon_quickswap_v2" and selected():
            raise ValueError("QuickSwap belongs to the shared service")
        settings = runtime(options.worker)
        LOG.setLevel(settings["log_level"])
        run(options.worker, options.state, stop, interval=settings["interval"],
            retry=settings["retry"], budget=settings["budget"], settings=settings,publish_telemetry=True)
    except Exception:
        parser.exit(1, "Peer service could not publish or acquire ownership.\n")
    finally:
        telemetry.stop()


if __name__ == "__main__":
    main()
