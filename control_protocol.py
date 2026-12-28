"""Pure, bounded Unix control protocol shared by broker and unprivileged client."""
import json

SOCKET_PATH = "/run/bot-dashboard-control/control.sock"
MAX_MESSAGE = 16384
UNITS = {
    "metis_netswap": "metis-bot.service",
    "cronos_mmfinance_v2": "bot-peer@cronos_mmfinance_v2.service",
    "polygon_quickswap_v2": "bot-peer@polygon_quickswap_v2.service",
    "celo_ubeswap_v2": "bot-peer@celo_ubeswap_v2.service",
}
NETSWAP = "metis_netswap"
QUICKSWAP = "polygon_quickswap_v2"
MANAGED = (NETSWAP, QUICKSWAP)
ACTIONS = ("start", "stop", "restart", "enable_boot", "disable_boot", "select_dry_run")
STATES = ("active", "inactive", "failed", "activating", "deactivating", "reloading", "unknown")
REASONS = ("available", "unavailable", "not_installed", "transitioning", "normal_cli_required",
           "mode_unknown", "boot_state_unknown", "broker_disconnected", "busy", "shared_service", "shared_conflict")
RESULTS = ("success", "denied", "busy", "unverified", "unavailable")


def unique_object(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("Duplicate key")
        result[key] = value
    return result


def decode(raw):
    if len(raw) > MAX_MESSAGE or not raw.endswith(b"\n") or b"\n" in raw[:-1]:
        raise ValueError("Invalid message")
    return json.loads(raw, object_pairs_hook=unique_object, parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))


def packet(data):
    raw = json.dumps(data, allow_nan=False, separators=(",", ":")).encode() + b"\n"
    if len(raw) > MAX_MESSAGE:
        raise ValueError("Message too large")
    return raw


def receive(sock):
    data = bytearray()
    while len(data) <= MAX_MESSAGE:
        part = sock.recv(min(4096, MAX_MESSAGE + 1 - len(data)))
        if not part:
            break
        data.extend(part)
        if b"\n" in data:
            return decode(bytes(data))
    raise ValueError("Incomplete or oversized message")


def unknown(worker, reason="broker_disconnected"):
    return {"id": worker, "state": "unknown", "mode": None, "observed_at": None,
            "pid": None, "uptime_seconds": None, "reboot_intent": None,
            "actions": [], "reason": reason, "invocation": None,
            "configuration_revision": None, "configured_markets": None}
