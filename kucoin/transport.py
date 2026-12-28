"""Host-bound KuCoin Classic transport. Only the public token endpoint uses POST."""

from base64 import b64encode
from dataclasses import dataclass, field
import hmac
from http.client import HTTPException, HTTPSConnection
import json
import os
import socket as socket
import ssl
from threading import Lock
from time import monotonic, sleep, time
from urllib.parse import urlencode, urlsplit

import websocket

from network_read import ReadRequests, dial

from .config import API_HOST, EXECUTION_SYMBOLS, WS_HOST, public_symbol


class Unavailable(RuntimeError):
    pass


@dataclass(frozen=True)
class Credentials:
    key: str = field(repr=False)
    secret: str = field(repr=False)
    passphrase: str = field(repr=False)
    version: str = "3"

    def __post_init__(self):
        if not all(isinstance(item, str) and item and item.isascii() and item.isprintable()
                   for item in (self.key, self.secret, self.passphrase)) or self.version not in {"2", "3"}:
            raise ValueError("invalid KuCoin credentials or key version")

    @classmethod
    def from_env(cls):
        return cls(*(os.getenv("KUCOIN_API_" + name, "") for name in ("KEY", "SECRET", "PASSPHRASE")),
                   os.getenv("KUCOIN_API_KEY_VERSION", "3"))

    def headers(self, target, timestamp, *, method="GET", body=""):
        def signature(value):
            return b64encode(hmac.digest(self.secret.encode(), value.encode(), "sha256")).decode()

        return {"KC-API-KEY": self.key, "KC-API-KEY-VERSION": self.version,
                "KC-API-TIMESTAMP": str(timestamp),
                "KC-API-SIGN": signature(f"{timestamp}{method}{target}{body}"),
                "KC-API-PASSPHRASE": signature(self.passphrase)}


class Quotas:
    """Shared local cooldown/pacing for public IP and private account pools."""
    def __init__(self):
        self.blocked = {"public": 0.0, "private": 0.0}
        self.next = {"public": 0.0, "private": 0.0}
        self.lock = Lock()


class ClassicRest:
    def __init__(self, settings, credentials=None, *, clock=monotonic, wall=time, connection=HTTPSConnection, wait=sleep, quotas=None):
        self.settings, self.credentials = settings, credentials
        self.clock, self.wall, self.connection = clock, wall, connection
        self.wait = wait
        self.quotas = Quotas() if quotas is None else quotas
        self._blocked, self._next, self._lock = self.quotas.blocked, self.quotas.next, self.quotas.lock
        self._read_requests = ReadRequests(capacity=4)

    def request(self, route, symbol=None):
        endpoints = {
            "time": ("GET", "/api/v1/timestamp", {}),
            "symbol": ("GET", f"/api/v2/symbols/{symbol}", {}),
            "depth": ("GET", "/api/v1/market/orderbook/level2_100", {"symbol": symbol}),
            "token": ("POST", "/api/v1/bullet-public", {}),
            "identity": ("GET", "/api/v1/user/api-key", {}),
            "balances": ("GET", "/api/v1/accounts", {"type": "trade"}),
            "fees": ("GET", "/api/v1/trade-fees", {"symbols": symbol}),
        }
        if (route not in endpoints or (route in {"symbol", "depth"} and not public_symbol(symbol))
                or (route == "fees" and symbol not in EXECUTION_SYMBOLS)):
            raise Unavailable("unsupported Classic Spot read")
        method, path, query = endpoints[route]
        target = path + ("?" + urlencode(query) if query else "")
        private = route in {"identity", "balances", "fees"}
        pool = "private" if private else "public"
        headers = {"Accept": "application/json"}
        if private:
            if self.credentials is None:
                raise Unavailable("read-only account credentials unavailable")
            server = self.request("time")
            now = int(self.wall() * 1000)
            if type(server) is not int or abs(server - now) > 2000:
                raise Unavailable("KuCoin clock skew exceeds read policy")
            headers.update(self.credentials.headers(target, now))
        try:
            return self._read_requests.call(
                lambda timeout: self._request(method, target, pool, headers, timeout=timeout), self.settings.timeout
            )
        except (TimeoutError, InterruptedError):
            raise Unavailable("KuCoin REST read deadline reached or cancelled") from None

    def _request(self, method, target, pool, headers, *, body=None, timeout=None, before_send=None):
        timeout = self.settings.timeout if timeout is None else min(timeout, self.settings.timeout)
        with self._lock:
            now = self.clock()
            if now < self._blocked[pool]:
                raise Unavailable("KuCoin REST rate limit cooling down")
            scheduled = max(now, self._next[pool])
            if scheduled - now >= timeout:
                raise Unavailable("KuCoin REST queue budget exceeded")
            self._next[pool] = scheduled + 0.2
        if scheduled > now:
            self.wait(scheduled - now)
        with self._lock:
            if self.clock() < self._blocked[pool]:
                raise Unavailable("KuCoin REST rate limit cooling down")
        conn = None
        try:
            conn = self.connection(API_HOST, timeout=timeout)
            conn._create_connection = lambda addr, timeout, source: dial(*addr, timeout, self.settings.ipv4)
            if before_send is not None:
                # Connect before the final authorization so DNS/TLS latency
                # cannot consume the permit before the POST is transmitted.
                conn.connect()
                if before_send() is not True:
                    raise Unavailable("Normal stopped or order deadline elapsed")
                with self._lock:
                    if self.clock() < self._blocked[pool]:
                        raise Unavailable("KuCoin REST rate limit cooling down")
            if body is None:
                conn.request(method, target, headers=headers)
            else:
                conn.request(method, target, body=body, headers=headers)
            response = conn.getresponse()
            raw = response.read(2**20 + 1)
            try:
                payload = json.loads(raw) if len(raw) <= 2**20 else {}
            except (ValueError, UnicodeError):
                payload = {}
            if response.status == 429 or (isinstance(payload, dict) and payload.get("code") == "429000"):
                value = response.getheader("gw-ratelimit-reset")
                retry = response.getheader("Retry-After")
                delays = []
                if value and value.isdigit():
                    delays.append(int(value) / 1000)
                if retry and retry.isdigit():
                    delays.append(int(retry))
                delay = max(delays, default=30)
                with self._lock:
                    self._blocked[pool] = max(self._blocked[pool], self.clock() + max(1, delay))
                raise Unavailable("KuCoin REST rate limited")
            if response.status == 200 and isinstance(payload, dict) and payload.get("code") == "200000":
                return payload["data"]
        except (OSError, HTTPException, ValueError, TypeError, KeyError):
            pass
        finally:
            if conn is not None:
                conn.close()
        raise Unavailable("KuCoin REST request unavailable")


def connect_ws(endpoint, token, identity, settings):
    parts = urlsplit(endpoint)
    if (parts.scheme, parts.netloc, parts.path, parts.query, parts.fragment) not in {
        ("wss", WS_HOST, "", "", ""), ("wss", WS_HOST, "/", "", "")
    }:
        raise Unavailable("unexpected Classic Spot WebSocket endpoint")
    raw = secure = None
    try:
        raw = dial(WS_HOST, 443, settings.timeout, settings.ipv4)
        secure = ssl.create_default_context().wrap_socket(raw, server_hostname=WS_HOST)
        channel = websocket.create_connection(
            f"wss://{WS_HOST}/?" + urlencode({"token": token, "connectId": identity}),
            timeout=settings.timeout, socket=secure, redirect_limit=0,
        )
        if channel.getstatus() != 101:
            raise Unavailable("KuCoin WebSocket upgrade rejected")
        return channel
    except Exception:
        if secure is not None:
            secure.close()
        elif raw is not None:
            raw.close()
        raise Unavailable("KuCoin public WebSocket connection unavailable") from None
