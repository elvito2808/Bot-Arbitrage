"""One-way, nonblocking projection of public service data. No Telegram credentials."""
from decimal import Decimal, localcontext
import json
import logging
import os
import queue
import socket
import stat
import threading
import time
import telemetry_writer as telemetry
from pathlib import Path

RUNTIME = Path("/run/metis-telegram")
GROUP_REQUEST = Path("/run/bot-arbitrage/request")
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
    telemetry.engine_event(kind,fields.get("key"))
    if _mode:
        try:
            _pending.put_nowait(dict(kind=kind, mode=_mode, at=time.time(), **fields))
        except queue.Full:
            logging.warning("Notification dropped (local buffer full)")


def health(venue, result):
    if enabled():
        emit("health", venue=venue, result=result, invocation=os.getenv("INVOCATION_ID"))


def observed(venue, read, *args, **kwargs):
    """Project the outcome of an existing read without changing its failure semantics."""
    start=time.monotonic()
    try:
        value = read(*args, **kwargs)
    except Exception as error:
        if venue=="KuCoin":telemetry.note("KuCoin",False,(time.monotonic()-start)*1000,reason="rate_limited" if str(error) in ("KuCoin REST rate limited","KuCoin REST rate limit cooling down") else "read_failed")
        health(venue, "Read failed")
        raise
    if value is not None:
        if venue=="KuCoin":telemetry.note("KuCoin",True,(time.monotonic()-start)*1000)
        health(venue, "Read succeeded")
    elif venue=="KuCoin":telemetry.note("KuCoin",False,(time.monotonic()-start)*1000)
    return value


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
    for request in (GROUP_REQUEST, RUNTIME / "request"):
        if _request(request, stop, blocked):
            return True
    return False


def _request(request, stop, blocked):
    """Only evaluated between cycles. No signal to an executing coordinator."""
    global _restart
    if not _mode:
        return False
    try:
        fd = os.open(request, os.O_NOFOLLOW | os.O_NONBLOCK | os.O_RDONLY)
        with os.fdopen(fd, "rb") as stream:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                return False
            target, action, expiry = stream.read(128).decode().split()
        if (target != os.getenv("INVOCATION_ID") or action not in ("stop_bot", "restart_bot")
                or not 0 < float(expiry) - time.time() <= 60):
            return False
        if not blocked:
            if action == "stop_bot" and os.getenv("METIS_MANAGED"):
                from service_setup import running, STATE
                running(STATE, False)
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
            if key.asset in ("METIS", "USDT", "M.USDC", "M.USDT", "ORBS", "USDC.E", "POL", "KCS")}


def fill_price(trade, actions, actuals, valuation):
    """Recover gross VWAP from the reconciled KuCoin Actual, never from a limit or P&L."""
    if len(actions) != len(actuals) or any(a["trade"] != trade["id"] for a in actions):
        return None
    orders = [(a, leg) for a, leg in zip(actions, actuals) if a["venue"] == "KuCoin"]
    swaps = [leg for a, leg in zip(actions, actuals)
             if a["venue"] == "NetSwap" and leg.status == "success"]
    if len(orders) != 1 or len(swaps) != 1 or trade["side"] not in ("buy", "sell"):
        return None
    action, fill = orders[0]
    proof = json.loads(action["intent"])
    payload = proof.get("payload", proof)
    sell = trade["side"] == "buy"
    if (action["operation"] != "fok" or fill.status != "success" or fill.net <= 0
            or fill.net != swaps[0].net or fill.net != Decimal(json.loads(trade["policy"])["amount"])
            or fill.net != Decimal(proof["net"]) or payload["side"] != ("sell" if sell else "buy")
            or fill.cash * swaps[0].cash >= 0 or (fill.cash > 0) != sell
            or len(fill.fees) != 1 or fill.fees[0][0] != "USDT" or fill.extra_cost
            or fill.valuation or fill.cash_valuation):
        return None
    if "payload" in proof and (payload["symbol"] != "METIS-USDT"
                               or payload["clientOid"] != action["identity"]
                               or Decimal(payload["size"]) != fill.net or proof["fee_currency"] != "USDT"):
        return None
    if action["actual"] is not None and fill.read(json.loads(action["actual"])) != fill:
        return None
    deltas = fill.deltas
    if (len(deltas) != 2 or len({k.account for k, _ in deltas}) != 1
            or any(k.venue != "KUCOIN" or k.account != proof.get("account", k.account) for k, _ in deltas)
            or {k.asset: value for k, value in deltas} !=
            {"METIS": -fill.net if sell else fill.net, "USDT": fill.cash}):
        return None
    with localcontext() as ctx:
        ctx.prec = 100
        # Signed cash already includes the fee. Reverse it only for the price.
        gross = fill.cash + fill.fees[0][1]
        if gross * fill.cash <= 0:
            return None
        price = abs(gross) / fill.net
        if "payload" in proof:
            limit = Decimal(payload["price"])
            if limit <= 0 or (price < limit if sell else price > limit):
                return None
        if valuation is not None and (Decimal(valuation["vwap_usdt"]) != price
                                      or valuation["order"] != fill.venue_id):
            return None
        return str(price)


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
                        price=fill_price(trade, actions, actuals, valuation) if status == "COMPLETE" else None)
    except Exception:
        data = {}
    emit("trade", identity=trade["id"], pair=trade["worker"], status=status, **data)
