"""Pure registry: no import of trading adapters, no systemctl/network access."""
from dataclasses import dataclass, asdict

PANELS = (
    ("dashboard", "Dashboard"), ("workers", "Workers"),
    ("configuration", "Configuration"), ("prices", "Live Prices"),
    ("opportunities", "Opportunities"), ("logs", "Live Logs"),
    ("balances", "Balances"), ("trades", "Trade History"),
    ("connections", "Connections"), ("notifications", "Notifications"),
    ("system", "System Monitor"), ("updates", "Updates & Backup"),
    ("security", "Security"),
)


@dataclass(frozen=True)
class Worker:
    id: str
    name: str
    network: str
    chain_id: int
    markets: tuple[str, ...]
    baseline: str


WORKERS = (
    Worker("metis_netswap", "NetSwap", "Metis", 1088,
           ("METIS/m.USDT", "METIS/m.USDC"), "managed"),
    Worker("cronos_mmfinance_v2", "MMFinance", "Cronos", 25, ("WCRO/USDC",), "diagnostic_only"),
    Worker("polygon_quickswap_v2", "QuickSwap", "Polygon", 137, ("ORBS/USDC.e",), "diagnostic_only"),
    Worker("celo_ubeswap_v2", "Ubeswap", "Celo", 42220, ("CELO/mcUSD",), "diagnostic_only"),
)


def worker_catalog():
    return [dict(asdict(w), state="unknown", observed_at=None, mode=None,
                 controls_available=False, reason="Lifecycle integration pending (F02).")
            for w in WORKERS]
