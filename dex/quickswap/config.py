"""Polygon PoS QuickSwap V2 qualification settings, independent of production."""
from dataclasses import dataclass

WORKER_ID = "polygon_quickswap_v2"
CHAIN_ID = 137
NATIVE = "POL"
NATIVE_DECIMALS = 18
RPC_URL = "https://polygon-bor-rpc.publicnode.com"
ROUTER = "0xa5e0829caced8ffdd4de3c43696c57f7d7a678ff"
FACTORY = "0x5757371414417b8c6caad45baef941abc7d3ab32"
INIT_HASH = "96e8ac4277198ff8b6f785478aa9a39f403cb768dd02cbee326c3e7da348845f"
PRAGUE_BLOCK = 73_440_256
RIO_BLOCK = 77_414_656
RIO_COINBASE = "0x7ee41d8a25641000661b1ef5e6ae8a00400466b0"
VALIDITY = 10
DEADLINE = 30
SLIPPAGE_BPS = 1


@dataclass(frozen=True)
class Pair:
    base: str
    quote: str
    pool: str
    base_decimals: int
    quote_decimals: int
    amount: int


PAIR = Pair(
    "0x614389eaae0a6821dc49062d56bda3d9d45fa2ff",
    "0x2791bca1f2de4661ed88a30c99a7a9449aa84174",
    "0xb2b6d423e535b57aad06e9866803b95fb66152ea",
    18, 6, 10_000 * 10**18,
)
