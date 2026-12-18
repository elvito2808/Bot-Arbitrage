"""One-way, nonblocking projection of public service data. No Telegram credentials."""
import json
import logging
import os
import queue
import socket
import stat
import threading
import time
from pathlib import Path

RUNTIME = Path("/run/metis-telegram")
_pending = queue.Queue(1000)
_mode = None
_restart = False


def enabled():
    return _mode is not None


def _forward():
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as channel:
        channel.settimeout(0.2)
        while True:
            event = _pending.get()
            try:
                channel.sendto(json.dumps(event, default=str).encode(), "/run/metis-events.sock")
            except Exception:
                logging.warning("Notification dropped (local receiver unavailable)")
            finally:
                _pending.task_done()


def emit(kind, **fields):
    if _mode:
        try:
            _pending.put_nowait(dict(kind=kind, mode=_mode, at=time.time(), **fields))
        except queue.Full:
            logging.warning("Notification dropped (local buffer full)")


def configure(settings):
    global _mode
    if not os.getenv("METIS_NOTIFY"):
        return
    if not _mode:
        try:
            threading.Thread(target=_forward, daemon=True).start()
        except RuntimeError:
            logging.warning("Notification forwarder unavailable")
            return
        _mode = settings.mode
        emit("service", text="Trading service started")
    emit("config", text=" ".join(
        f"{pair} enabled={s.enabled} amount={s.amount} threshold={s.profit_threshold} interval={s.interval}"
        for pair, s in (("m.USDT", settings), ("m.USDC", settings.usdc)) if s))


def shutdown():
    if _mode:
        emit("service", text="Trading service exiting")
        deadline = time.monotonic() + 1
        while _pending.unfinished_tasks and time.monotonic() < deadline:
            time.sleep(.01)
    if _restart:
        raise SystemExit(75)


def drain(stop, blocked=False):
    """Only evaluated between cycles. No signal to an executing coordinator."""
    global _restart
    if not _mode:
        return False
    try:
        fd = os.open(RUNTIME / "request", os.O_NOFOLLOW | os.O_NONBLOCK | os.O_RDONLY)
        with os.fdopen(fd, "rb") as stream:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                return False
            target, action, expiry = stream.read(128).decode().split()
        if (target != os.getenv("INVOCATION_ID") or action not in ("stop_bot", "restart_bot")
                or not 0 < float(expiry) - time.time() <= 60):
            return False
        if not blocked:
            _restart = action == "restart_bot"
            stop.set()
        return True
    except (OSError, ValueError):
        return False


def opportunity(stable, side, amount, profit, reason):
    if _mode and profit is not None and profit > 0:
        emit("opportunity", text=f"METIS/{stable} {side} NetSwap, "
             f"{'sell' if side == 'buy' else 'buy'} KuCoin amount={amount} "
             f"estimated profit={profit} USDT eligibility={reason}")


def paper(inventory):
    return {f"{v.upper()}/{a.upper()}": str(value)
            for v, assets in inventory.items() for a, value in assets.items()}


def real(values):
    return {f"{key.venue}/{key.asset}": str(value) for key, value in values.items()
            if key.asset in ("METIS", "USDT", "M.USDC", "M.USDT")}


def outcome(trade, status, actions=(), actuals=(), valuation=None):
    if not _mode or not trade:
        return
    data = {}
    try:
        if actions and actuals and all(actuals):
            positions = json.loads(actions[0]["observation"])["positions"]
            data = dict(before={key["venue"] + "/" + key["asset"]: value
                                for key, value, _, _ in positions},
                        changes=[(k.venue + "/" + k.asset, str(v))
                                 for actual in actuals for k, v in actual.deltas],
                        price=(valuation or {}).get("vwap_usdt"))
    except Exception:
        data = {}
    emit("trade", identity=trade["id"], pair=trade["worker"], status=status, **data)
