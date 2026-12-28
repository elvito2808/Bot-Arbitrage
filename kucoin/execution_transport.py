"""Isolated Classic HF order port. The read-only CLI never constructs it."""

import json
import re
from time import monotonic, time
from urllib.parse import urlencode

from .client import number
from .config import SYMBOLS, public_symbol
from .transport import ClassicRest, Credentials, Unavailable


class ClassicOrderPort:
    def __init__(self, settings, credentials, authorize, *, clock=monotonic, wall=time, symbols=None, **transport):
        if not isinstance(credentials, Credentials) or credentials.version != "3":
            raise ValueError("verified Classic Spot v3 order credentials required")
        self.symbols = frozenset(SYMBOLS if symbols is None else symbols)
        if not self.symbols or any(not public_symbol(s) for s in self.symbols):
            raise ValueError("invalid explicit Classic order symbols")
        self.rest = ClassicRest(settings, credentials, clock=clock, wall=wall, **transport)
        self.authorize, self.clock, self.wall = authorize, clock, wall

    def _request(self, method, target, deadline, payload=None):
        body = json.dumps(payload, separators=(",", ":"), ensure_ascii=True) if payload else ""
        server = self.rest._request("GET", "/api/v1/timestamp", "public", {"Accept": "application/json"},
                                    timeout=deadline - self.clock())
        stamp = int(self.wall() * 1000)
        if (type(server) is not int or abs(stamp - server) > 2000 or deadline <= self.clock()
                or (method == "POST" and self.authorize() is not True)):
            raise Unavailable("Classic order clock, time budget or authorization unavailable")
        headers = self.rest.credentials.headers(target, stamp, method=method, body=body)
        headers.update({"Accept": "application/json", "Content-Type": "application/json"})
        return self.rest._request(method, target, "private", headers, body=body or None,
                                  timeout=deadline - self.clock(),
                                  before_send=(lambda: self.authorize() is True and self.clock() < deadline)
                                  if method == "POST" else None)

    @staticmethod
    def _identity(value):
        if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", value):
            raise Unavailable("invalid exchange identity")
        return value

    def submit(self, order):
        if (set(order) != {"clientOid", "symbol", "side", "type", "timeInForce", "price", "size"}
                or order["symbol"] not in self.symbols or order["side"] not in ("buy", "sell")
                or order["type"] != "limit" or order["timeInForce"] != "FOK"
                or len(self._identity(order["clientOid"])) > 40):
            raise Unavailable("only bounded Classic spot FOK is permitted")
        number(order["price"])
        number(order["size"])
        return self._request("POST", "/api/v1/hf/orders", self.clock() + self.rest.settings.timeout, order)

    def lookup(self, symbol, client_oid, timeout):
        if symbol not in self.symbols:
            raise Unavailable("unsupported Classic symbol")
        target = "/api/v1/hf/orders/client-order/" + self._identity(client_oid) + "?" + urlencode({"symbol": symbol})
        return self._request("GET", target, self.clock() + timeout)

    def fills(self, symbol, order_id, timeout):
        if symbol not in self.symbols:
            raise Unavailable("unsupported Classic symbol")
        order_id = self._identity(order_id)
        deadline = self.clock() + timeout
        query = {"symbol": symbol, "orderId": order_id}
        fills, fills_seen = [], set()
        previous_cursor = None
        for _ in range(100):
            page = self._request("GET", "/api/v1/hf/fills?" + urlencode(query), deadline)
            if not isinstance(page, dict) or not isinstance(page.get("items"), list):
                return [], False
            items, cursor = page["items"], page.get("lastId")
            if not items:
                return fills, True
            if type(cursor) is not int or cursor <= 0 or (previous_cursor is not None and cursor >= previous_cursor) or len(items) > 100:
                return [], False
            for item in items:
                if (not isinstance(item, dict) or type(item.get("id")) is not int
                        or item["id"] <= 0 or item["id"] in fills_seen or item.get("orderId") != order_id
                        or item.get("symbol") != symbol):
                    return [], False
                fills_seen.add(item["id"])
            fills.extend(items)
            previous_cursor = cursor
            query["lastId"] = cursor
        return [], False
