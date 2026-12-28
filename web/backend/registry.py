"""Pure registry: no import of trading adapters, no systemctl/network access."""
from dataclasses import dataclass, asdict
from control_protocol import UNITS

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


assert tuple(w.id for w in WORKERS) == tuple(UNITS)


def worker_catalog(statuses=None):
    if statuses is None:
        from .control import unavailable
        statuses = [unavailable(w.id) for w in WORKERS]
    by_id = {row["id"]: row for row in statuses}
    return [dict(asdict(w) | {"markets":by_id[w.id]["configured_markets"] or w.markets, "baseline":"managed" if w.id=="polygon_quickswap_v2" and by_id[w.id]["mode"] in ("Normal","Dry-Run") else w.baseline},
                 **{k:v for k,v in by_id[w.id].items() if k != "id"},
                 controls_available=bool(by_id[w.id]["actions"]))
            for w in WORKERS]
