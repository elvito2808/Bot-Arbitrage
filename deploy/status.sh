#!/usr/bin/env bash
# Read-only sanitized handoff; no credentials, journal, full config or git remote URL.
set -euo pipefail
export LC_ALL=C
root=/opt/bot-arbitrage-releases
echo '=== BOT DEPLOYMENT STATUS ==='
printf 'Runtime pointer: '
readlink "$root/current" || echo unavailable
for path in /opt/metis-bot /opt/bot-arbitrage-web; do
    printf '%s: ' "$path"
    readlink "$path" || echo 'not a release alias'
done
/usr/bin/python3 -B - <<'PY'
import json,re
from pathlib import Path
p=Path("/var/lib/bot-dashboard-maintenance/catalog.json")
try:
    d=json.loads(p.read_text())
    for k in ("active","previous","upstream"):
        s=d.get(k)
        print(f"Catalog {k}: {s if isinstance(s,str) and re.fullmatch('[a-f0-9]{40}',s) else 'unknown'}")
    print("Pending/running maintenance:",any(j.get("state") in ("pending","running") for j in d.get("jobs",[]) if isinstance(j,dict)))
except (OSError,ValueError,TypeError):
    print("Catalog unavailable")
PY
for unit in web-dashboard.service bot-dashboard-control.socket bot-dashboard-public-proxy.service bot-dashboard-public-firewall.service metis-bot.service bot-peer@cronos_mmfinance_v2.service bot-peer@polygon_quickswap_v2.service bot-peer@celo_ubeswap_v2.service; do
    printf '%s: ' "$unit"
    systemctl show -p ActiveState --value "$unit" || true
done
echo '=== RELEASE DISK USAGE ==='
df -h "$root"
for p in "$root"/versions/*; do
    [[ -d "$p" && ! -L "$p" && "${p##*/}" =~ ^[0-9a-f]{40}$ ]] || continue
    du -sh -- "$p"
done
for p in /root/Bot-Arbitrage /root/Bot-Arbitrage-web-trial /opt/metis-bot-legacy-d660cb5; do
    [[ ! -d "$p" || -L "$p" ]] || du -sh -- "$p"
done
echo '=== STATUS END ==='
