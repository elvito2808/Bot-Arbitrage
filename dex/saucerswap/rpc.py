"""Read-only JSON-RPC transport and source-derived ABI encoding."""

from contextvars import ContextVar
import json
import logging
from pathlib import Path
from http.client import HTTPException, HTTPSConnection
import socket
import ssl
from time import monotonic
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, HTTPSHandler, build_opener

import requests
from requests.adapters import HTTPAdapter
from urllib3.connection import HTTPSConnection as PoolHTTPSConnection
from urllib3.connectionpool import HTTPSConnectionPool
from urllib3.exceptions import NameResolutionError
from web3 import Web3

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
    for nested in (getattr(error, "__cause__", None), getattr(error, "__context__", None),
                   *(error.args[:1] if isinstance(error, requests.ConnectionError) else ())):
        if isinstance(nested, (NameResolutionError, socket.gaierror)) or isinstance(
            getattr(nested, "reason", None), NameResolutionError
        ):
            return "DNS resolution failed"
    if isinstance(error, socket.gaierror):
        return "DNS resolution failed"
    if isinstance(error, ssl.SSLError):
        return "TLS verification or handshake failed"
    if isinstance(error, (OSError, HTTPException)):
        return "connection or HTTP response failed"
    return "invalid response"


_rpc_trace = ContextVar("rpc_trace", default=None)


class RpcTrace:
    def __init__(self, logger, operation):
        self.logger = logger
        self.operation = operation
        self.started = monotonic()
        self.current = None
        self.stage_started = self.started

    def stage(self, name):
        now = monotonic()
        if self.current:
            self.logger.info("RPC trace %s %s completed in %.3fs", self.operation, self.current, now - self.stage_started)
        self.current = name
        self.stage_started = now
        self.logger.info("RPC trace %s %s started", self.operation, name)

    def finish(self, outcome):
        now = monotonic()
        self.logger.info("RPC trace %s %s phase=%s phase_seconds=%.3f total_seconds=%.3f",
                         self.operation, outcome, self.current, now - self.stage_started, now - self.started)


class TracedPoolConnection(PoolHTTPSConnection):
    ipv4 = False

    def _new_conn(self):
        trace = _rpc_trace.get()
        if trace is None and not self.ipv4:
            return super()._new_conn()
        sock = dial(self.host, self.port, self.timeout, ipv4=self.ipv4, trace=trace)
        try:
            for option in self.socket_options or ():
                sock.setsockopt(*option)
        except OSError:
            sock.close()
            raise
        if trace:
            trace.stage("tls_or_proxy_tunnel")
        return sock

    def _tunnel(self):
        trace = _rpc_trace.get()
        if trace:
            trace.stage("proxy_connect")
        super()._tunnel()
        if trace:
            trace.stage("tls")

    def connect(self):
        super().connect()
        trace = _rpc_trace.get()
        if trace:
            trace.stage("http_request_and_headers")


class IPv4PoolConnection(TracedPoolConnection):
    ipv4 = True


class TracedPool(HTTPSConnectionPool):
    ConnectionCls = TracedPoolConnection


class IPv4Pool(HTTPSConnectionPool):
    ConnectionCls = IPv4PoolConnection


class RpcAdapter(HTTPAdapter):
    def __init__(self, ipv4):
        self.https_pool = IPv4Pool if ipv4 else TracedPool
        super().__init__()

    def init_poolmanager(self, *args, **kwargs):
        super().init_poolmanager(*args, **kwargs)
        self.poolmanager.pool_classes_by_scheme = self.poolmanager.pool_classes_by_scheme | {"https": self.https_pool}

    def proxy_manager_for(self, *args, **kwargs):
        manager = super().proxy_manager_for(*args, **kwargs)
        manager.pool_classes_by_scheme = manager.pool_classes_by_scheme | {"https": self.https_pool}
        return manager


class RpcSession(requests.Session):
    def __init__(self, ipv4, trace_enabled):
        super().__init__()
        if ipv4 or trace_enabled:
            self.mount("https://", RpcAdapter(ipv4))
        self.timeout = 5
        self.request_ids = ()

    def get_redirect_target(self, response):
        return None

    def request(self, method, url, **kwargs):
        body = json.loads(kwargs["data"])
        self.request_ids = tuple(item["id"] for item in body) if isinstance(body, list) else (body["id"],)
        kwargs.update(timeout=self.timeout, allow_redirects=False, stream=True)
        trace = _rpc_trace.get()
        if trace:
            trace.stage("http_request_and_headers")
        response = super().request(method, url, **kwargs)
        if trace:
            trace.stage("http_body")
        try:
            if not 200 <= response.status_code < 300:
                raise requests.HTTPError(response=response)
            data = bytearray()
            for chunk in response.iter_content(65536):
                data.extend(chunk)
                if len(data) > 2**20:
                    raise ValueError("oversized RPC response")
            response._content = bytes(data)
            if trace:
                trace.stage("json_decode")
            return response
        finally:
            response.close()


class ReadOnlyHTTPProvider(Web3.HTTPProvider):
    # The SDK's debug messages include the full RPC URL and decoded response.
    logger = logging.Logger("arbitrage.rpc.provider", logging.CRITICAL)
    logger.addHandler(logging.NullHandler())


class ReadOnlyRpc:
    METHODS = frozenset({
        "eth_chainId", "eth_blockNumber", "eth_getBlockByNumber", "eth_getCode",
        "eth_getBalance", "eth_call", "eth_estimateGas", "eth_gasPrice", "eth_getTransactionCount",
        "eth_getTransactionByHash", "eth_getTransactionReceipt",
    })

    def __init__(self, url, timeout=5, *, ipv4=False, trace_logger=None):
        self._timeout = timeout
        self._trace_logger = trace_logger
        self._session = RpcSession(ipv4, trace_logger is not None)
        self._provider = ReadOnlyHTTPProvider(https_rpc(url), session=self._session,
                                              exception_retry_configuration=None)
        self._requests = ReadRequests()
        self._single_only = False

    def __call__(self, method, *params):
        self._validate(method)
        result, ids = self._exchange(method, self._provider.make_request, method, params)
        return self._result(result, ids[0], method)

    def read_many(self, calls):
        calls = tuple(calls)
        for method, *_ in calls:
            self._validate(method)
        if len(calls) <= 1 or self._single_only:
            return tuple(self(method, *params) for method, *params in calls)
        try:
            result, ids = self._exchange("RPC batch", self._provider.make_batch_request,
                                         [(method, params) for method, *params in calls])
        except TransportError as error:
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
        return tuple(self._result(by_id.get(identity), identity, call[0])
                     for identity, call in zip(ids, calls, strict=True))

    def _validate(self, method):
        if method not in self.METHODS:
            raise RpcError("RPC method is outside the read-only interface")

    def _exchange(self, label, operation, *args):
        def exchange(timeout):
            self._session.timeout = timeout
            trace = RpcTrace(self._trace_logger, label) if self._trace_logger is not None else None
            token = _rpc_trace.set(trace)
            try:
                result = operation(*args)
            except Exception:
                if trace:
                    trace.finish("failed")
                raise
            else:
                if trace:
                    trace.finish("completed")
                return result, self._session.request_ids
            finally:
                _rpc_trace.reset(token)

        try:
            return self._requests.call(exchange, None if label == "eth_chainId" else self._timeout)
        except requests.HTTPError as error:
            status = error.response.status_code if error.response is not None else None
            detail = f"HTTP {status}" if status is not None else "HTTP request failed"
        except requests.Timeout:
            detail = "timeout or read budget exhausted"
        except requests.exceptions.SSLError:
            detail = "TLS verification or handshake failed"
        except (OSError, HTTPException, AttributeError, ValueError, TypeError) as error:
            detail = failure_reason(error)
        raise TransportError(f"{label}: {detail}") from None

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
