"""Celo Ubeswap V2 deployment and fixed-pair qualification settings."""

from dataclasses import dataclass
from decimal import Decimal

from config import address, rpc_endpoint


WORKER_ID = "celo_ubeswap_v2"
CHAIN_ID = 42220
RPC_URL = "https://forno.celo.org"
ROUTER = "0xe3d8bd6aed4f159bc8000a9cd47cffdb95f96121"
FACTORY = "0x62d5b84be28a183abb507e125b384122d2c25fae"
INIT_HASH = "b3b8ff62960acea3a88039ebcf80699f15786f1b17cebd82802f7375827a339c"
VALIDITY = 10
DEADLINE = 30
SLIPPAGE_BPS = 1


@dataclass(frozen=True)
class Pair:
    base: str
    quote: str
    pool: str
    base_symbol: str
    quote_symbol: str
    amount: Decimal

    def __post_init__(self):
        object.__setattr__(self, "base", address(self.base))
        object.__setattr__(self, "quote", address(self.quote))
        object.__setattr__(self, "pool", address(self.pool))
        if (self.base == self.quote or not self.base_symbol or not self.quote_symbol
                or not isinstance(self.amount, Decimal) or not self.amount.is_finite()
                or self.amount <= 0):
            raise ValueError("invalid Ubeswap pair configuration")


PAIR = Pair(
    "0x471ece3750da237f93b8e339c536989b8978a438",
    "0x918146359264c492bd6934071c6bd31c854edbc3",
    "0xb460f9ae1fea4f77107146c1960bb1c978118816",
    "CELO",
    "mcUSD",
    Decimal("1000"),
)


def celo_endpoint():
    from connection_config import resolve
    return resolve("celo_ubeswap_v2",lambda:rpc_endpoint("celo", RPC_URL))
