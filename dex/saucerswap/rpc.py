"""Read-only JSON-RPC transport and source-derived ABI encoding."""

import json
from pathlib import Path
from http.client import HTTPException, HTTPSConnection
import socket
import ssl
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener

from network_read import ReadRequests, dial

from Crypto.Hash import keccak
from eth_abi import decode, encode
from eth_abi.exceptions import DecodingError, EncodingError

from .config import https_rpc


ABI = json.loads((Path(__file__).parent / "abi" / "v1.json").read_text())


def calldata(method, *args):
    inputs, _ = ABI[method]
    signature = f"{method}({','.join(inputs)})"
    selector = keccak.new(digest_bits=256, data=signature.encode("ascii")).digest()[:4]
    return "0x" + (selector + encode(inputs, args)).hex()


class RpcError(RuntimeError):
    pass


class TransportError(RpcError):
    """Application-generated network diagnostic with no response text or URL."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class IPv4HTTPS(HTTPSHandler):
    def https_open(self, request):
        def connection(*args, **options):
            conn = HTTPSConnection(*args, **options)
            conn._create_connection = lambda addr, timeout, source: dial(*addr, timeout, ipv4=True)
            return conn
        return self.do_open(connection, request, context=self._context)


def https_opener(ipv4):
    return build_opener(NoRedirect(), IPv4HTTPS()) if ipv4 else build_opener(NoRedirect())


def failure_reason(error):
    if isinstance(error, HTTPError):
        return f"HTTP {error.code}"
    if isinstance(error, URLError):
        error = error.reason
    if isinstance(error, InterruptedError):
        return "shutdown requested"
    if isinstance(error, TimeoutError):
        return "timeout or read budget exhausted"
    if isinstance(error, socket.gaierror):
        return "DNS resolution failed"
    if isinstance(error, ssl.SSLError):
        return "TLS verification or handshake failed"
    if isinstance(error, (OSError, HTTPException)):
        return "connection or HTTP response failed"
    return "invalid response"


class ReadOnlyRpc:
    METHODS = frozenset({
        "eth_chainId", "eth_blockNumber", "eth_getBlockByNumber", "eth_getCode",
        "eth_getBalance", "eth_call", "eth_estimateGas", "eth_gasPrice", "eth_getTransactionCount",
        "eth_getTransactionByHash", "eth_getTransactionReceipt",
    })

    def __init__(self, url, timeout=5, *, ipv4=False):
        self._url = https_rpc(url)
        self._timeout = timeout
        self._opener = https_opener(ipv4)
        self._requests = ReadRequests()

    def __call__(self, method, *params):
        return self._result(self._exchange(method, self._payload(1, method, params)), 1, method)

    def read_many(self, calls):
        calls = tuple(calls)
        payload = [self._payload(index, method, params)
                   for index, (method, *params) in enumerate(calls, 1)]
        if not calls:
            return ()
        if len(calls) == 1 or getattr(self, "_single_only", False):
            return tuple(self(method, *params) for method, *params in calls)
        try:
            result = self._exchange("RPC batch", payload)
        except RpcError as error:
            if str(error) not in {"RPC batch: HTTP 400", "RPC batch: HTTP 415", "RPC batch: HTTP 422"}:
                raise
            result = None
        if result is None or (isinstance(result, dict) and isinstance(result.get("error"), dict)
                              and result["error"].get("code") in (-32600, -32601, -32602)):
            self._single_only = True
            return tuple(self(method, *params) for method, *params in calls)
        if not isinstance(result, list) or len(result) != len(calls):
            raise RpcError("RPC batch: incomplete JSON-RPC response")
        by_id = {}
        for row in result:
            if not isinstance(row, dict) or type(row.get("id")) is not int or row["id"] in by_id:
                raise RpcError("RPC batch: invalid or duplicate response ID")
            by_id[row["id"]] = row
        return tuple(self._result(by_id.get(index), index, call[0])
                     for index, call in enumerate(calls, 1))

    def _payload(self, identity, method, params):
        if method not in self.METHODS:
            raise RpcError("RPC method is outside the read-only interface")
        return {"jsonrpc": "2.0", "id": identity, "method": method, "params": params}

    def _exchange(self, label, payload):
        request = Request(self._url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})

        def exchange(timeout):
            with self._opener.open(request, timeout=timeout) as response:
                payload = response.read(2**20 + 1)
            if len(payload) > 2**20:
                raise ValueError
            return json.loads(payload)

        try:
            return self._requests.call(exchange, self._timeout)
        except (OSError, HTTPException, ValueError, TypeError) as error:
            raise TransportError(f"{label}: {failure_reason(error)}") from None

    @staticmethod
    def _result(result, identity, method):
        if (isinstance(result, dict) and result.get("jsonrpc") == "2.0"
                and type(result.get("id")) is int and result["id"] == identity):
            error = result.get("error")
            if isinstance(error, dict) and type(error.get("code")) is int:
                raise TransportError(f"{method}: JSON-RPC error {error['code']}")
            if "error" not in result and "result" in result:
                return result["result"]
        raise TransportError(f"{method}: invalid JSON-RPC response")


def rpc_reads(rpc, calls):
    read_many = getattr(type(rpc), "read_many", None)
    return read_many(rpc, calls) if read_many else tuple(rpc(method, *params) for method, *params in calls)


def quantity(value):
    if not isinstance(value, str) or not value.startswith("0x"):
        raise RpcError("invalid RPC quantity")
    try:
        result = int(value[2:], 16)
    except ValueError:
        raise RpcError("invalid RPC quantity") from None
    if result < 0 or hex(result) != value.lower():
        raise RpcError("invalid RPC quantity")
    return result


def contract_call(rpc, block, target, method, *args):
    raw = rpc("eth_call", {"to": target, "data": calldata(method, *args)}, block)
    return decode_contract_result(method, raw)


def decode_contract_result(method, raw):
    try:
        if not isinstance(raw, str) or not raw.startswith("0x"):
            raise ValueError("invalid RPC data")
        payload = bytes.fromhex(raw[2:])
        outputs = ABI[method][1]
        values = decode(outputs, payload)
        if encode(outputs, values) != payload:
            raise ValueError("noncanonical ABI response")
    except (ValueError, TypeError, OverflowError, DecodingError, EncodingError):
        raise RpcError(f"{method} returned invalid ABI data") from None
    return values[0] if len(values) == 1 else values
