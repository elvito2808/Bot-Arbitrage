"""Public defaults and local RPC endpoint configuration."""

from pathlib import Path
import re
import tomllib
from urllib.parse import urlsplit


def https_rpc(value: str) -> str:
    try:
        parts = urlsplit(value)
        valid = parts.scheme == "https" and parts.hostname and not parts.fragment
        _ = parts.port
    except ValueError:
        valid = False
    if not valid:
        raise ValueError("configure a valid HTTPS RPC URL")
    return value


LOCAL_RPC_CONFIG = Path(__file__).resolve().with_name("rpc.local.toml")


def rpc_endpoint(network, default):
    try:
        with LOCAL_RPC_CONFIG.open("rb") as config_file:
            config = tomllib.load(config_file)
    except FileNotFoundError:
        return default
    except (ValueError, OSError):
        raise ValueError("cannot read rpc.local.toml") from None
    overrides = config.get("rpc", {})
    if not isinstance(overrides, dict) or (overrides and network not in overrides):
        raise ValueError("expected a network endpoint under [rpc]")
    return https_rpc(overrides.get(network, default))


def address(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"0x[0-9a-fA-F]{40}", value):
        raise ValueError("invalid EVM address")
    return value.lower()
