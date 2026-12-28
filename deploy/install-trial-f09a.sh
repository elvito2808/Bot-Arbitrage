#!/usr/bin/env bash
# Owner-local bootstrap of the specifically tested F09-A candidate.
# No package downloads, public listener, TLS/Xray changes or trading startup.
set -Eeuo pipefail
umask 077
trap 'printf "\nTRIAL INSTALL STOPPED at line %s (status %s). Do not rerun blindly.\n" "$LINENO" "$?" >&2' ERR
die(){ printf 'TRIAL INSTALL STOPPED: %s\n' "$*" >&2; exit 1; }
say(){ printf '\n=== %s ===\n' "$*"; }
[[ $(id -u) == 0 ]] || die "Run as local root"
SHA=a56625512d3721f5b84863ca794d35df07a45827
ROOT=/opt/bot-arbitrage-releases
SLOT="$ROOT/versions/$SHA"
OLD=/opt/metis-bot-legacy-d660cb5
D="$SLOT/web/deploy"
SYS=/etc/systemd/system
exec 9>/run/bot-trial-install.lock
flock -n 9 || die "Another install is running"
[[ -d "$SLOT" && ! -L "$SLOT" ]] || die "Tested release missing"
say "Verifying sealed release and existing backup"
cd "$SLOT/web"
/usr/bin/python3 -EsB - "$SHA" <<'PY'
import sys
from release_manager import Releases, fingerprint
from maintenance_queue import Queue
from maintenance_vault import Vault
sha=sys.argv[1]
c=Queue().read()
r=next(x for x in c["releases"] if x["sha"]==sha)
if not all(x=="pass" for x in r["tests"].values()) or fingerprint(Releases().slot(sha),0)!=r["fingerprint"]:
    raise SystemExit("Tested release mismatch")
b=next(x for x in c["backups"] if x["verified"])
Vault().validate(b["id"])
print("Verified release and backup: OK")
PY
if [[ -L "$ROOT/current" ]]; then
    [[ $(readlink "$ROOT/current") == "versions/$SHA" ]] || die "Different active release"
elif [[ -e "$ROOT/current" ]]; then
    die "Unexpected current path"
fi
check_alias(){
    local p="$1" target="$2"
    if [[ -L "$p" ]]; then
        [[ $(readlink "$p") == "$target" ]] || die "Unexpected alias: $p"
    elif [[ -e "$p" ]]; then
        [[ "$p" == /opt/metis-bot && -d "$p" && ! -e "$OLD" && ! -L "$OLD" ]] || die "Unexpected directory: $p"
    fi
}
check_alias /opt/metis-bot "$ROOT/current/bot"
check_alias /opt/bot-arbitrage-web "$ROOT/current/web"
if [[ -e "$OLD" || -L "$OLD" ]]; then
    [[ -d "$OLD" && ! -L "$OLD" && $(stat -c %u "$OLD") == 0 ]] || die "Unsafe legacy path"
fi
if [[ -L /opt/metis-bot && -L /opt/bot-arbitrage-web ]] &&
   systemctl is-active --quiet web-dashboard.service &&
   [[ $(curl -sS --max-time 5 -o /dev/null -w '%{http_code}' http://127.0.0.1:8765/api/v1/workers || true) == 401 ]]; then
    say "WEB DASHBOARD ALREADY INSTALLED"
    exit 0
fi
say "Checking managed service state"
for unit in metis-bot.service metis-resume.service \
    bot-peer@cronos_mmfinance_v2.service bot-peer@polygon_quickswap_v2.service bot-peer@celo_ubeswap_v2.service \
    bot-rpc-probe@metis_netswap.service bot-rpc-probe@cronos_mmfinance_v2.service bot-rpc-probe@polygon_quickswap_v2.service bot-rpc-probe@celo_ubeswap_v2.service
do
    state=$(systemctl show -p ActiveState --value "$unit")
    job=$(systemctl show -p Job --value "$unit")
    printf '%s: %s\n' "$unit" "$state"
    [[ "$state" == inactive && ( -z "$job" || "$job" == 0 ) ]] || die "Safely stop $unit first"
done
# No force stop of trading processes; companion and web are non-trading services.
for unit in web-dashboard.service bot-dashboard-control.socket metis-telegram.service metis-telegram.socket
do
    if [[ $(systemctl show -p LoadState --value "$unit") == loaded ]]; then
        systemctl stop "$unit"
    fi
done
LEGACY=/opt/metis-bot
[[ -d "$OLD" ]] && LEGACY="$OLD"
[[ -d "$LEGACY" && ! -L "$LEGACY" ]] || die "Legacy runtime not found"
say "Selecting and disarming Dry-Run"
cd "$LEGACY"
printf '1\n' | .venv/bin/python -EsB -c 'import owner_cli; owner_cli.select_mode()'
.venv/bin/python -EsB - <<'PY'
import owner_cli
from dex.netswap import cli
from execution_journal import service_ownership
from service_setup import STATE
with cli.operator_lock(), service_ownership(STATE):
    owner_cli.require_stopped()
    if cli.config(cli.CONFIG)[0].mode!="Dry-Run":
        raise SystemExit("Dry-Run not selected")
    cli.check_transition("Dry-Run")
    owner_cli.disarm()
print("Dry-Run selected; reboot intent stopped")
PY
say "Provisioning independent service users"
ensure_account(){
    local name="$1" group="$2"
    if ! getent passwd "$name" >/dev/null; then
        if [[ "$name" == "$group" ]]; then
            useradd --system --user-group --no-create-home --shell /usr/sbin/nologin "$name"
        else
            useradd --system --no-create-home --gid "$group" --shell /usr/sbin/nologin "$name"
        fi
    fi
    [[ $(id -u "$name") != 0 && $(id -gn "$name") == "$group" && $(id -Gn "$name") == "$group" ]] || die "Unexpected account privileges: $name"
    local shell
    shell=$(getent passwd "$name" | cut -d: -f7)
    [[ "$shell" == /usr/sbin/nologin || "$shell" == /bin/false ]] || die "Unexpected login shell: $name"
}
ensure_account bot-dashboard bot-dashboard
for w in cronos_mmfinance_v2 polygon_quickswap_v2 celo_ubeswap_v2
do
    ensure_account "bot-peer-$w" "bot-peer-$w"
    ensure_account "bot-rpc-$w" "bot-peer-$w"
done
ensure_account bot-rpc-metis_netswap metis-bot
say "Installing restricted systemd configuration"
for f in metis-bot.service metis-resume.service metis-telegram.service metis-telegram.socket
do
    install -m 644 "$D/$f" "$SYS/$f"
done
for f in web-dashboard.service bot-dashboard-control.socket bot-dashboard-control@.service bot-peer@.service bot-rpc-probe@.service bot-rpc-probe@metis_netswap.service
do
    install -m 644 "$D/$f.example" "$SYS/$f"
done
install -m 644 "$D/metis-bot.conf" /etc/tmpfiles.d/metis-bot.conf
install -m 644 "$D/bot-dashboard-config.conf.example" /etc/tmpfiles.d/bot-dashboard-config.conf
install -m 644 "$D/49-metis-telegram.rules" /etc/polkit-1/rules.d/49-metis-telegram.rules
install -d -m 755 "$SYS/metis-bot.service.d" "$SYS/metis-telegram.service.d" "$SYS/web-dashboard.service.d"
install -m 644 "$D/setup.conf" "$SYS/metis-bot.service.d/setup.conf"
install -m 644 "$D/telegram.conf" "$SYS/metis-bot.service.d/telegram.conf"
install -m 644 "$D/companion.conf" "$SYS/metis-telegram.service.d/companion.conf"
cat > "$SYS/metis-bot.service.d/99-trial-safety.conf" <<'EOF'
[Service]
LoadCredential=
InaccessiblePaths=-/etc/metis-bot/credentials
ExecStartPre=/opt/metis-bot/.venv/bin/python -EsB -c "import json,sys; from pathlib import Path; sys.exit(0 if json.loads(Path('/etc/metis-bot/service.json').read_text())['mode']=='Dry-Run' and Path('/etc/metis-bot/approved-mode').read_text().strip()=='Dry-Run' else 1)"
EOF
cat > "$SYS/web-dashboard.service.d/trial.conf" <<'EOF'
[Service]
Environment=DASHBOARD_CONTROL=1
Environment=DASHBOARD_ORIGIN=http://127.0.0.1:8765
EOF
chmod 644 "$SYS/metis-bot.service.d/99-trial-safety.conf" "$SYS/web-dashboard.service.d/trial.conf"
systemd-tmpfiles --create /etc/tmpfiles.d/metis-bot.conf /etc/tmpfiles.d/bot-dashboard-config.conf
say "Migrating code pointers, preserving legacy installation"
cd "$SLOT/web"
[[ -L "$ROOT/current" ]] || ln -s "versions/$SHA" "$ROOT/current"
if [[ -d /opt/metis-bot && ! -L /opt/metis-bot ]]; then
    mv -T /opt/metis-bot "$OLD"
fi
[[ -L /opt/metis-bot ]] || ln -s "$ROOT/current/bot" /opt/metis-bot
[[ -L /opt/bot-arbitrage-web ]] || ln -s "$ROOT/current/web" /opt/bot-arbitrage-web
/usr/bin/python3 -EsB - "$SHA" <<'PY'
import sys
from release_manager import Releases
from maintenance_queue import Queue
r=Releases()
r.installed_layout()
if r.active()!=sys.argv[1]: raise SystemExit("Release pointer mismatch")
q=Queue()
with q.lock():
    c=q.read()
    if c["active"] not in (None,sys.argv[1]): raise SystemExit("Catalog active version mismatch")
    c["active"]=sys.argv[1]
    q.write(c)
PY
install -m 755 "$D/metis-bot" /usr/local/bin/metis-bot
cd /opt/metis-bot
runuser -u metis-bot -- .venv/bin/python -EsB shared_service.py verify
say "Provisioning private dashboard login"
if [[ ! -e /var/lib/bot-dashboard ]]; then
    install -d -m 700 -o bot-dashboard -g bot-dashboard /var/lib/bot-dashboard
fi
cd /opt/bot-arbitrage-web
if [[ ! -e /var/lib/bot-dashboard/web-dashboard.sqlite3 ]]; then
    runuser -u bot-dashboard -- .web-venv/bin/python -EsB -m web.backend.admin /var/lib/bot-dashboard
fi
say "Starting dashboard on private loopback"
systemctl daemon-reload
systemctl start bot-dashboard-control.socket
systemctl start web-dashboard.service
curl --retry 5 --retry-connrefused -fsS --max-time 10 http://127.0.0.1:8765/api/v1/health
printf '\n'
[[ $(curl -sS --max-time 10 -o /dev/null -w '%{http_code}' http://127.0.0.1:8765/api/v1/workers) == 401 ]] || die "Authentication check failed"
systemctl enable bot-dashboard-control.socket web-dashboard.service
systemctl start metis-telegram.socket metis-telegram.service || printf 'Telegram requires inspection\n' >&2
say "WEB DASHBOARD INSTALLED"
