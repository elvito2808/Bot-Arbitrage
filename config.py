"""Public defaults and local RPC endpoint configuration."""

from pathlib import Path
import tomllib

from dex.saucerswap.config import https_rpc


RPC_ENDPOINTS = {
    "hedera": "https://mainnet.hashio.io/api",
    "metis": "https://andromeda.metis.io/?owner=1088",
}
LOCAL_RPC_CONFIG = Path(__file__).resolve().with_name("rpc.local.toml")


def rpc_endpoint(network):
    default = RPC_ENDPOINTS[network]
    try:
        with LOCAL_RPC_CONFIG.open("rb") as config_file:
            config = tomllib.load(config_file)
    except FileNotFoundError:
        return default
    except (ValueError, OSError):
        raise ValueError("cannot read rpc.local.toml") from None
    overrides = config.get("rpc", {})
    if not isinstance(overrides, dict) or overrides.keys() - RPC_ENDPOINTS.keys():
        raise ValueError("expected hedera and metis endpoints under [rpc]")
    return https_rpc(overrides.get(network, default))
