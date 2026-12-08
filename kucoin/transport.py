"""Host-bound KuCoin Classic transport. Only the public token endpoint uses POST."""

from base64 import b64encode
from dataclasses import dataclass, field
import hmac
from http.client import HTTPException, HTTPSConnection
import json
import os
import socket
import ssl
from threading import Lock
from time import monotonic, sleep, time
from urllib.parse import urlencode, urlsplit

import websocket

from .config import API_HOST, WS_HOST


class Unavailable(RuntimeError):
    pass


def dial(host, port, timeout, ipv4):
    if not ipv4:
        return socket.create_connection((host, port), timeout)
    deadline = monotonic() + timeout
    for family, kind, proto, _, addr in socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM):
        stream = socket.socket(family, kind, proto)
        try:
            budget = deadline - monotonic()
            if budget <= 0:
                raise TimeoutError
            stream.settimeout(budget)
            stream.connect(addr)
            return stream
        except OSError:
            stream.close()
    raise OSError("IPv4 connection unavailable")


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


class ClassicRest:
    def __init__(self, settings, credentials=None, *, clock=monotonic, wall=time, connection=HTTPSConnection, wait=sleep):
        self.settings, self.credentials = settings, credentials
        self.clock, self.wall, self.connection = clock, wall, connection
        self.wait = wait
        self._blocked = {"public": 0.0, "private": 0.0}
        self._next = {"public": 0.0, "private": 0.0}
        self._lock = Lock()

    def request(self, route, symbol=None):
        endpoints = {
            "time": ("GET", "/api/v1/timestamp", {}),
            "symbol": ("GET", f"/api/v2/symbols/{symbol}", {}),
            "depth": ("GET", "/api/v1/market/orderbook/level2_100", {"symbol": symbol}),
            "token": ("POST", "/api/v1/bullet-public", {}),
            "balances": ("GET", "/api/v1/accounts", {"type": "trade"}),
            "fees": ("GET", "/api/v1/trade-fees", {"symbols": symbol}),
        }
        if route not in endpoints or (route in {"symbol", "depth", "fees"} and symbol not in {"HBAR-USDT", "METIS-USDT"}):
            raise Unavailable("unsupported Classic Spot read")
        method, path, query = endpoints[route]
        target = path + ("?" + urlencode(query) if query else "")
        private = route in {"balances", "fees"}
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
        return self._request(method, target, pool, headers)

    def _request(self, method, target, pool, headers, *, body=None, timeout=None):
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
