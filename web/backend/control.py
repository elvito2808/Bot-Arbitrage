"""Unprivileged dashboard client. Never import trading adapters or invoke systemctl."""
import re
import socket
import struct

from control_protocol import (ACTIONS, NETSWAP, QUICKSWAP, REASONS, RESULTS, SOCKET_PATH,
                              STATES, UNITS, packet, receive, unknown)


def unavailable(worker):
    return unknown(worker) | {"revision": None}


def validate_status(data, worker):
    """Reject malformed peer responses instead of showing invented state."""
    keys = set(unknown(worker)) | {"revision"}
    if not isinstance(data, dict) or set(data)!=keys or data["id"]!=worker:
        raise ValueError("Invalid status")
    if data["state"] not in STATES or data["reason"] not in REASONS:
        raise ValueError("Invalid status")
    if data["mode"] not in (None,"Normal","Dry-Run","Read-only"):
        raise ValueError("Invalid mode")
    if worker not in (NETSWAP,QUICKSWAP) and data["mode"] not in (None,"Read-only"):
        raise ValueError("Invalid peer mode")
    if data["reboot_intent"] is not None and type(data["reboot_intent"]) is not bool:
        raise ValueError("Invalid reboot intent")
    for key in ("pid","observed_at","uptime_seconds"):
        if data[key] is not None and (type(data[key]) is not int or data[key] < 0):
            raise ValueError("Invalid observation")
    if data["invocation"] is not None and (not isinstance(data["invocation"],str) or
            not re.fullmatch(r"[a-f0-9]{32}",data["invocation"])):
        raise ValueError("Invalid invocation")
    configured=data["configuration_revision"]
    if configured is not None and (not isinstance(configured,str) or not re.fullmatch(r"[a-f0-9]{64}",configured)):
        raise ValueError("Invalid configuration revision")
    markets=data["configured_markets"]
    if markets is not None and (not isinstance(markets,list) or not 1<=len(markets)<=2
            or any(not isinstance(m,str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,20}/[A-Za-z0-9._-]{1,20}",m) for m in markets)):
        raise ValueError("Invalid configured market")
    if not isinstance(data["revision"],str) or not re.fullmatch(r"[a-f0-9]{64}",data["revision"]):
        raise ValueError("Invalid revision")
    if not isinstance(data["actions"],list) or any(a not in ACTIONS for a in data["actions"]):
        raise ValueError("Invalid actions")
    if len(set(data["actions"])) != len(data["actions"]):
        raise ValueError("Duplicate actions")
    if data["state"]=="unknown" and data["actions"]:
        raise ValueError("Unknown observation cannot be controlled")
    if data["state"]!="unknown" and data["observed_at"] is None:
        raise ValueError("Missing observation time")
    managed=worker==NETSWAP or worker==QUICKSWAP and data["mode"] in ("Normal","Dry-Run")
    if managed and any(a in data["actions"] for a in ("enable_boot","disable_boot")):
        raise ValueError("Invalid NetSwap action")
    if not managed and "select_dry_run" in data["actions"]:
        raise ValueError("Invalid peer action")
    if managed and data["mode"] not in ("Dry-Run","Normal") and any(a in data["actions"] for a in ("start","restart")):
        raise ValueError("Invalid managed control mode")
    return data


class DisabledControl:
    def maintenance(self,message):
        return {"result":"unavailable"}

    def operations(self,message):
        return {"result":"unavailable"}

    def finance(self,message):
        return {"result":"unavailable"}

    def telemetry(self,message):
        return {"result":"unavailable"}

    def configuration(self, message):
        from .configuration import unavailable
        return unavailable()

    def statuses(self):
        return False,[unavailable(w) for w in UNITS]

    def operate(self, worker, action, expected):
        return {"result":"unavailable","worker":unavailable(worker)}


class UnixControl:
    def _exchange(self, message, timeout):
        with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as channel:
            channel.settimeout(4)
            channel.connect(SOCKET_PATH)
            raw = channel.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,struct.calcsize("3i"))
            if struct.unpack("3i",raw)[1] != 0:
                raise PermissionError("Untrusted broker")
            channel.settimeout(timeout)
            channel.sendall(packet(message))
            return receive(channel)

    def maintenance(self,message):
        from .maintenance import validate
        try:return validate(message,self._exchange(message,15))
        except (OSError,ValueError,TypeError,KeyError,AttributeError,ArithmeticError):return {"result":"unavailable"}

    def operations(self,message):
        from .operations import validate
        try:return validate(message,self._exchange(message,45))
        except (OSError,ValueError,TypeError,KeyError,AttributeError,ArithmeticError):return {"result":"unavailable"}

    def finance(self,message):
        from .finance import validate
        try:return validate(message,self._exchange(message,20))
        except (OSError,ValueError,TypeError,KeyError,AttributeError,ArithmeticError):return {"result":"unavailable"}

    def telemetry(self,message):
        from .telemetry import validate
        try:return validate(message,self._exchange(message,40))
        except (OSError,ValueError,TypeError,KeyError,AttributeError):return {"result":"unavailable"}

    def configuration(self,message):
        from .configuration import validate_response, unavailable
        try:
            return validate_response(message["scope"],self._exchange(message,90))
        except (OSError,ValueError,TypeError,KeyError,AttributeError):
            return unavailable("unavailable" if message["action"] in ("config_get","config_version") else "unverified")

    def statuses(self):
        try:
            response = self._exchange({"action":"status_all"},45)
            if set(response)!={"workers"} or not isinstance(response["workers"],list):
                raise ValueError("Invalid status response")
            rows = response["workers"]
            if len(rows)!=len(UNITS):
                raise ValueError("Missing workers")
            by_id = {row["id"]:row for row in rows}
            if set(by_id)!=set(UNITS):
                raise ValueError("Wrong worker set")
            return True,[validate_status(by_id[w],w) for w in UNITS]
        except (OSError,ValueError,TypeError,KeyError,AttributeError):
            return False,[unavailable(w) for w in UNITS]

    def operate(self, worker, action, expected):
        if worker not in UNITS or action not in ACTIONS:
            raise ValueError("Invalid operation")
        try:
            response = self._exchange({"action":action,"worker":worker,"expected":expected},145)
            if set(response)!={"result","worker"} or response["result"] not in RESULTS:
                raise ValueError("Invalid operation response")
            return {"result":response["result"],"worker":validate_status(response["worker"],worker)}
        except (OSError,ValueError,TypeError,KeyError,AttributeError):
            # A request may have been accepted: no retry, read status instead.
            return {"result":"unverified","worker":unavailable(worker)}
