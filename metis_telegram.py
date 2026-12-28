"""Owner-only Telegram companion. No trading imports or account access."""
import http.client
import json
import logging
import os
from pathlib import Path
import pwd
import re
import secrets
import socket
import struct
import subprocess
import threading
import time

from telegram_store import Store, timestamp
from lifecycle_lock import lifecycle_lock

DATABASE = "/var/lib/metis-telegram/state.sqlite"
REQUEST = Path("/run/metis-telegram/request")
UNIT = "metis-bot.service"
ACTIONS = ("start_bot", "stop_bot", "restart_bot")
LOGS = ("logs", "trade_logs", "error_logs")
COMMANDS = ("start", "status", *ACTIONS, "balance", "profit", "last_trade", *LOGS, "errors", "config", "help")
MENU = " ".join("/"+name for name in COMMANDS) + "\nLogs accept 1–100 lines (default 20). Confirm actions within 60 seconds."


class Retry(Exception):
    pass


def api(token, method, **payload):
    connection = http.client.HTTPSConnection("api.telegram.org", timeout=35)
    try:
        connection.request("POST", "/bot"+token+"/"+method, json.dumps(payload),
                           {"Content-Type": "application/json"})
        response = connection.getresponse()
        data = json.loads(response.read(4000000))
        if response.status != 200 or data.get("ok") is not True:
            raise Retry(int(data.get("parameters", {}).get("retry_after", 0)))
        return data["result"]
    finally:
        connection.close()


def deliver(store, send):
    now = time.time()
    with store.db:store.expire_tests(now)
    if now < store.get("rate", 0):
        return
    row = store.db.execute("SELECT id,body,tries FROM queue WHERE due<=? ORDER BY rank,rowid LIMIT 1",
                           (now,)).fetchone()
    if not row:
        return
    identity, body, tries = row
    tracked=store.db.execute("SELECT event,expires FROM dashboard_delivery WHERE queue_id=?",(identity,)).fetchone()
    test=tracked is not None and tracked[0]=="test"
    if test:
        # At most one outbound attempt; never retry an ambiguous test send.
        with store.db:
            store.db.execute("DELETE FROM queue WHERE id=?",(identity,))
            if now>=tracked[1]:
                store.delivery(identity,"expired")
                return
            store.delivery(identity,"unverified",attempt=True)
    try:
        send(body)
    except Exception as error:
        retry = error.args[0] if isinstance(error, Retry) else 0
        delay = max(retry, min(300, 2**min(tries+1, 9)))
        with store.db:
            store.put("rate", time.time()+max(1, retry))
            if test and isinstance(error,Retry):store.delivery(identity,"failed")
            if not test:
                store.db.execute("UPDATE queue SET due=?, tries=tries+1 WHERE id=?", (time.time()+delay, identity))
                store.delivery(identity,"retrying",attempt=True)
    else:
        with store.db:
            store.put("rate", time.time()+1)
            store.db.execute("DELETE FROM queue WHERE id=?", (identity,))
            store.delivery(identity,"sent",attempt=not test)


def systemctl(*args):
    return subprocess.run(["/usr/bin/systemctl", "--no-ask-password", *args, UNIT],
                          check=True, timeout=8, capture_output=True, text=True).stdout.strip()


def state():
    return systemctl("show", "-p", "ActiveState", "--value")


def control(action, *, request=None):
    if action not in ACTIONS:
        return "Blocked"
    # Covers both the companion itself and installed root CLI/web callers.
    # No retry if another operator owns the lifecycle lock.
    try:
        with lifecycle_lock():
            return _control(action, request=REQUEST if request is None else request)
    except (OSError, PermissionError):
        return "Blocked – lifecycle busy or unavailable"


def _control(action, *, request):
    old = systemctl("show", "-p", "InvocationID", "--value")
    current = state()
    if action == "start_bot" or (action == "restart_bot" and current == "inactive"):
        if current not in ("inactive", "failed"):
            return "Blocked – service already running or transitioning"
        systemctl("start")
    elif current == "active" and re.fullmatch("[a-f0-9]{32}", old):
        temp = request.with_suffix(".tmp")
        temp.write_text(f"{old} {action} {time.time()+50}")
        temp.chmod(0o644)
        temp.replace(request)
    else:
        return "Blocked – no active service"
    try:
        for _ in range(60):
            time.sleep(1)
            current = state()
            if action == "stop_bot":
                if current == "inactive" and systemctl("show", "-p", "Result", "--value") == "success":
                    return "Stopped"
            elif current == "active":
                new = systemctl("show", "-p", "InvocationID", "--value")
                if new and new != old:
                    time.sleep(2)
                    if state() == "active" and new == systemctl("show", "-p", "InvocationID", "--value"):
                        return "Started" if action == "start_bot" else "Restarted"
    finally:
        request.unlink(missing_ok=True)
    return "Blocked or unverified – check /status"


def status(store, mode):
    try:
        properties = systemctl("show", "-p", "ActiveState", "-p", "InvocationID")
        unit = dict(line.split("=", 1) for line in properties.splitlines() if "=" in line)
    except (OSError, subprocess.SubprocessError):
        unit = {}
    now = time.time()
    active = unit.get("ActiveState") or "Unknown"
    invocation = unit.get("InvocationID")
    lines = [f"Last observed mode: {mode}", f"Trading service: {active} at {timestamp(now)}"]
    try:
        from shared_control import selected
        venues=("Metis","QuickSwap","KuCoin") if selected() else ("Metis","KuCoin")
    except Exception:venues=("Metis","KuCoin")
    for venue in venues:
        observation = store.get(mode + " health " + venue)
        if not observation:
            result = "Unknown (missing evidence)"
        else:
            at = observation["at"]
            if active != "active":
                result = "Unknown (service not confirmed active)"
            elif not invocation or observation["invocation"] != invocation:
                result = "Unknown (unverified service invocation)"
            elif not 0 <= now - at < 60:
                result = "Unknown (stale evidence or clock skew)"
            else:
                result = observation["result"]
            result += " at " + timestamp(at)
        lines.append(f"{venue}: {result}")
    lines.append("Trading readiness: Unknown. Service state and reads alone cannot establish readiness.")
    return "\n".join(lines)


def reply(store, mode, cmd, args):
    if cmd in ("help", "start"):
        return MENU
    if cmd == "status":
        return status(store, mode)
    if cmd in ("config", "balance", "profit", "last_trade"):
        return store.get(mode+cmd, "Unavailable")
    if cmd == "errors":
        return "\n".join(f"{key} {count}" for key, count in store.get("errors", {}).items()) or "No active errors"
    if cmd in LOGS:
        if args and (len(args) != 1 or not re.fullmatch("[0-9]{1,3}", args[0])):
            return "Use 1–100 lines"
        count = min(100, max(1, int(args[0]))) if args else 20
        rows = store.db.execute("SELECT line FROM history WHERE category=? ORDER BY rowid DESC LIMIT ?",
                                (cmd, count)).fetchall()
        return "\n".join(line for line, in reversed(rows)) or "No entries"
    return MENU


def command(store, update, user, chat, now):
    uid = update["update_id"]
    if uid < store.get("offset", 0):
        return
    store.put("offset", uid+1)
    msg = update.get("message", {})
    sender, room = msg.get("from", {}), msg.get("chat", {})
    if (type(room.get("id")) is not int or type(sender.get("id")) is not int
            or room.get("type") != "private" or room.get("id") != chat or sender.get("id") != user
            or sender.get("is_bot") or "forward_origin" in msg or "via_bot" in msg
            or not 0 <= now-msg.get("date", 0) < 60 or msg.get("message_id", 0) <= store.get("message", 0)):
        return
    store.put("message", msg["message_id"])
    parts = msg.get("text", "").split()
    if not parts or not parts[0].startswith("/"):
        return
    mode = store.get("mode", "Mode unknown")
    cmd, args = parts[0][1:], parts[1:]
    if cmd in ACTIONS and not args:
        code = secrets.token_hex(8)
        store.put("confirm", [code, cmd, now+60])
        answer = f"Confirm /{cmd} within 60 seconds with /confirm {code}"
    elif cmd == "confirm":
        pending = store.get("confirm")
        if pending and args == pending[:1] and now < pending[2]:
            store.put("confirm", None)
            return pending[1]
        answer = "Invalid or expired confirmation"
    else:
        answer = reply(store, mode, cmd, args)
    for start in range(0, len(answer), 3600):
        store.enqueue(2, ("" if cmd == "status" else mode+" ")+answer[start:start+3600])


def poll(token, user, chat):
    store = Store(DATABASE)
    menu = [{"command": name, "description": name.replace("_", " ").capitalize()} for name in COMMANDS]
    configured = False
    def report(ok,started,reason):
        try:
            from telemetry_writer import atomic
            from telemetry_schema import observation, HEX32
            invocation=os.getenv("INVOCATION_ID","")
            if HEX32.fullmatch(invocation):
                atomic(REQUEST.parent/"dashboard-health.json",
                       dict(invocation=invocation,health=observation("Telegram","success" if ok else "failed",
                           time.time(),latency_ms=(time.monotonic()-started)*1000,
                           reason=reason,source="telegram_poll")))
        except Exception:pass
    while True:
        try:
            if not configured:
                try:
                    api(token, "setMyCommands", commands=menu, scope={"type": "chat", "chat_id": chat})
                    configured = True
                except Exception:
                    # An owner who has never started the bot may have no chat yet.
                    pass
            started=time.monotonic()
            try:
                updates = api(token, "getUpdates", offset=store.get("offset", 0), timeout=25,
                              allowed_updates=["message"])
            except Exception as error:
                report(False,started,"rate_limited" if isinstance(error,Retry) and error.args and error.args[0]>0 else "read_failed")
                raise
            report(True,started,"read_ok")
            for update in updates:
                with store.db:
                    action = command(store, update, user, chat, time.time())
                # Commit replay protection before any side effect. Never retry ambiguous control.
                if action:
                    try:
                        result = control(action)
                    except Exception:
                        result = "Blocked or unverified – check /status"
                    with store.db:
                        store.enqueue(2, store.get("mode", "Mode unknown")+" "+action+" "+result)
        except Exception as error:
            time.sleep(max(5, error.args[0] if isinstance(error, Retry) else 0))


def monitor():
    """Track externally initiated stops and crashes too. Only transitions are sent."""
    store = Store(DATABASE)
    while True:
        try:
            current = state()
            if current in ("inactive", "failed", "active"):
                invocation = systemctl("show", "-p", "InvocationID", "--value") if current == "active" else ""
                previous = store.get("service_state")
                if previous != [current, invocation]:
                    with store.db:
                        store.put("service_state", [current, invocation])
                        if previous and current != "active":
                            mode = store.get("mode", "Mode unknown")
                            store.alert("service","ERROR" if current=="failed" else "INFO",mode,2,mode + " Trading service " + current)
                        if previous and current == previous[0] == "active":
                            store.alert("service","INFO",store.get("mode"),2,store.get("mode", "Mode unknown") + " Trading service restarted")
        except (OSError, subprocess.SubprocessError):
            pass
        time.sleep(5)


def sender(token, chat):
    store = Store(DATABASE)
    from notification_schema import DIRECTORY, RUNTIME, test_request, read_public, load_policy, revision
    from telemetry_writer import atomic
    from telemetry_schema import HEX32
    last=0
    while True:
        now=time.time()
        try:
            request=test_request(read_public(DIRECTORY/"test.json"))
            with store.db:store.test_alert(request,now)
        except Exception:pass
        if now-last>=2:
            try:
                invocation=os.getenv("INVOCATION_ID","")
                if HEX32.fullmatch(invocation):
                    try:applied=revision(load_policy())
                    except Exception:applied=None
                    atomic(RUNTIME,dict(invocation=invocation,at=now,revision=applied,
                        queued=store.db.execute("SELECT count(*) FROM queue").fetchone()[0],
                        history=store.dashboard_history()))
                last=now
            except Exception:pass
        deliver(store, lambda body: api(token, "sendMessage", chat_id=chat, text=body,
                                       link_preview_options={"is_disabled": True}))
        time.sleep(.25)


def receive(channel, bot_uid, store):
    raw, ancillary, flags, _ = channel.recvmsg(16384, socket.CMSG_SPACE(12))
    if flags or not any(level == socket.SOL_SOCKET and kind == socket.SCM_CREDENTIALS and
                        struct.unpack("3i", data)[1] == bot_uid for level, kind, data in ancillary):
        return
    with store.db:
        store.ingest(json.loads(raw))


def bind_owner(store, token, user, chat):
    # Telegram update and message sequences belong to the bot and chat.
    # Preserve each replay watermark across rotations. Never store a token.
    scope = f"{token.split(':', 1)[0]}/{user}/{chat}"
    with store.db:
        previous = store.get("owner_scope")
        if previous != scope:
            if previous:
                store.put("watermark/"+previous, [store.get("offset", 0), store.get("message", 0)])
                offset, message = store.get("watermark/"+scope, [0, 0])
                store.put("offset", offset)
                store.put("message", message)
            store.put("confirm", None)
            store.put("owner_scope", scope)


def main():
    if not os.geteuid():
        raise SystemExit("Unprivileged service required")
    directory = Path(os.environ["CREDENTIALS_DIRECTORY"])
    profile = directory / "telegram_profile"
    if profile.is_file():
        values = json.loads(profile.read_text())
        token, user, chat = values["token"], int(values["user"]), int(values["chat"])
    else:
        source = directory / "telegram_token"
        token = (source if source.is_file() else directory / "token").read_text().strip()
        user, chat = int(os.environ["OWNER_USER_ID"]), int(os.environ["OWNER_CHAT_ID"])
    if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", token):
        raise SystemExit("Invalid Telegram credential")
    if user <= 0 or chat <= 0:
        raise SystemExit("Private owner IDs required")
    store = Store(DATABASE)
    bind_owner(store, token, user, chat)
    channel = socket.socket(fileno=3)
    channel.setsockopt(socket.SOL_SOCKET, socket.SO_PASSCRED, 1)
    bot_uid = pwd.getpwnam("metis-bot").pw_uid
    threading.excepthook = lambda _: os._exit(1)
    threading.Thread(target=monitor, daemon=True).start()
    threading.Thread(target=poll, args=(token, user, chat), daemon=True).start()
    threading.Thread(target=sender, args=(token, chat), daemon=True).start()
    while True:
        try:
            receive(channel, bot_uid, store)
        except (ValueError, KeyError, TypeError):
            logging.warning("Invalid notification dropped")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        raise SystemExit("Telegram companion unavailable") from None
