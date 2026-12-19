"""Historical candidates for read-only inspection, see project/evidence/mmfinance/M5.md."""
from dataclasses import dataclass

from config import address

CHAIN_ID = 25
RPC_URL = "https://evm.cronos.com"
ROUTER = "0x145677fc4d9b8f19b5d56d1820c48e0443049a30"
FACTORY = "0xd590cc180601aecd6eeadd9b7f2b7611519544f4"


@dataclass(frozen=True)
class Pair:
    base: str
    quote: str
    pool: str
    base_symbol: str
    quote_symbol: str
    base_decimals: int
    quote_decimals: int
    amount_atomic: int
    enabled: bool = True

    def __post_init__(self):
        for name in ("base", "quote", "pool"):
            object.__setattr__(self, name, address(getattr(self, name)))
        targets = {self.base, self.quote, self.pool, ROUTER, FACTORY}
        if len(targets) != 5 or "0x" + "0" * 40 in targets:
            raise ValueError("invalid or duplicate contract")
        for scale in (self.base_decimals, self.quote_decimals):
            if type(scale) is not int or not 0 <= scale <= 255:
                raise ValueError("invalid decimals")
        if type(self.amount_atomic) is not int or not 0 < self.amount_atomic < 2**112:
            raise ValueError("invalid atomic amount")
        if type(self.enabled) is not bool:
            raise ValueError("invalid enabled flag")


PAIR = Pair(
    "0x5C7F8A570d578ED84E63fdFA7b1eE72dEae1AE23",
    "0xc21223249CA28397B4B6541dfFaEcC539BfF0c59",
    "0xa68466208F1A3Eb21650320D2520ee8eBA5ba623",
    "WCRO", "USDC", 18, 6, 500 * 10**18,
)
