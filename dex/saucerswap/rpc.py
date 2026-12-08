"""Read-only JSON-RPC transport and source-derived ABI encoding."""

import json
from pathlib import Path
from urllib.request import HTTPRedirectHandler, Request, build_opener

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


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class ReadOnlyRpc:
    METHODS = frozenset({
        "eth_chainId", "eth_blockNumber", "eth_getBlockByNumber", "eth_getCode",
        "eth_getBalance", "eth_call", "eth_estimateGas", "eth_gasPrice", "eth_getTransactionCount",
        "eth_getTransactionByHash", "eth_getTransactionReceipt",
    })

    def __init__(self, url, timeout=5):
        self._url = https_rpc(url)
        self._timeout = timeout
        self._opener = build_opener(NoRedirect())

    def __call__(self, method, *params):
        if method not in self.METHODS:
            raise RpcError("RPC method is outside the read-only interface")
        try:
            request = Request(self._url, data=json.dumps({
                "jsonrpc": "2.0", "id": 1, "method": method, "params": params,
            }).encode(), headers={"Content-Type": "application/json"})
            with self._opener.open(request, timeout=self._timeout) as response:
                payload = response.read(2**20 + 1)
            if len(payload) > 2**20:
                raise ValueError("oversized response")
            result = json.loads(payload)
            if result["jsonrpc"] == "2.0" and result["id"] == 1 and "error" not in result:
                return result["result"]
        except (OSError, ValueError, KeyError, TypeError):
            pass
        raise RpcError(f"{method} failed")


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
