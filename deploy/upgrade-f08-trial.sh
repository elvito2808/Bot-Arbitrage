#!/usr/bin/env bash
# Historical F08 migration only. F11+ uses deploy/update-main.sh.
# Run only from the reviewed checkout at the exact approved SHA.
set -euo pipefail
umask 022
[[ $EUID -eq 0 && $# -eq 1 && "$1" =~ ^[0-9a-f]{40}$ ]]
SHA="$1"
ROOT=/opt/bot-arbitrage-releases
SLOT="$ROOT/versions/$SHA"
OLD=a56625512d3721f5b84863ca794d35df07a45827
cd "$(dirname "$0")/.."
test "$(git rev-parse HEAD)" = "$SHA"
test -z "$(git status --porcelain)"
test "$(readlink "$ROOT/current")" = "versions/$OLD"
test -f /etc/systemd/system/metis-bot.service.d/99-trial-safety.conf
/usr/bin/python3 -EsB tools/trial_preflight.py
test ! -e "$SLOT"
! pgrep -u bot-release-test >/dev/null
test -t 0
build=$(mktemp -d /var/tmp/bot-f08.XXXXXXXX)
trap 'rm -rf -- "$build"' EXIT
# No production credentials are in the bundle or dependency cache.
git bundle create "$build/source.bundle" HEAD
chown -R bot-release-test:bot-release-test "$build"
cd "$build"
install -d -m 755 -o bot-release-test -g bot-release-test "$SLOT"
runuser -u bot-release-test -- git clone "$build/source.bundle" "$build/source"
runuser -u bot-release-test -- git -C "$build/source" checkout -B feature/web-admin-dashboard "$SHA"
runuser -u bot-release-test -- git -C "$build/source" remote set-url origin https://github.com/elvito2808/Bot-Arbitrage
runuser -u bot-release-test -- mkdir "$build/wheels" "$build/npm"
runuser -u bot-release-test -- /usr/bin/python3 -m venv "$build/download"
runuser -u bot-release-test -- "$build/download/bin/python" -m pip download --only-binary=:all: -d "$build/wheels" -r "$build/source/requirements.txt"
runuser -u bot-release-test -- "$build/download/bin/python" -m pip download --only-binary=:all: -d "$build/wheels" -r "$build/source/web/requirements.lock"
runuser -u bot-release-test -- /usr/bin/npm --prefix "$build/source/web/frontend" ci --ignore-scripts --cache "$build/npm"
# npm ci leaves ignored node_modules; prepare_release rejects tracked changes.
runuser -u bot-release-test -- /usr/bin/python3 "$build/source/tools/prepare_release.py" --checkout "$build/source" --slot "$SLOT" --sha "$SHA" --wheels "$build/wheels" --cache "$build/npm"
! pgrep -u bot-release-test >/dev/null
(cd /opt/metis-bot; .venv/bin/python -EsB - "$SHA" <<'PY'
import sys,pwd,subprocess
from pathlib import Path
from release_manager import Releases,fingerprint,ROOT
from maintenance_queue import Queue
from maintenance_schema import LIMIT
sha=sys.argv[1]
slot=ROOT/"versions"/sha
before=fingerprint(slot,pwd.getpwnam("bot-release-test").pw_uid)
subprocess.run(["chown","-hR","root:root",str(slot)],check=True)
if fingerprint(slot,0)!=before:raise SystemExit("Seal changed")
def runner(cmd,cwd):
    from release_manager import sandbox
    from unittest.mock import patch
    print("Testing:",cmd[0],cmd[-1],flush=True)
    # Keep the identical installed sandbox. Only expose a bounded failure log
    # to the local owner terminal, never to the dashboard or catalog.
    original_run=subprocess.run
    def capture(args,**kwargs):
        kwargs.update(stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,errors="replace")
        try:
            return original_run(args,**kwargs)
        except subprocess.CalledProcessError as error:
            print((error.stdout or "")[-24000:],flush=True)
            raise
        except subprocess.TimeoutExpired as error:
            output=error.stdout or ""
            if isinstance(output,bytes):output=output.decode(errors="replace")
            print(output[-24000:],flush=True)
            raise
    with patch.object(subprocess,"run",side_effect=capture):
        sandbox(cmd,cwd)
record=Releases(runner=runner).test(sha)
print(record,flush=True)
if any(v!="pass" for v in record["tests"].values()):raise SystemExit("TEST GATE FAILED")
q=Queue()
with q.lock():
    c=q.read()
    c["releases"]=[record,*[r for r in c["releases"] if r["sha"]!=sha]][:LIMIT]
    q.write(c)
PY
)
echo "=== F08 RELEASE TESTS PASSED ==="
echo "Use the existing Workers panel to Safe Stop / Disable on boot for each worker before continuing."
read -r -p "Type ACTIVATE to switch reviewed release: " choice
test "$choice" = ACTIVATE
# Require idle workers and probes; never forcibly interrupt trading.
for unit in metis-bot.service metis-resume.service bot-peer@cronos_mmfinance_v2.service bot-peer@polygon_quickswap_v2.service bot-peer@celo_ubeswap_v2.service bot-rpc-probe@metis_netswap.service bot-rpc-probe@cronos_mmfinance_v2.service bot-rpc-probe@polygon_quickswap_v2.service bot-rpc-probe@celo_ubeswap_v2.service; do
    test "$(systemctl show -p ActiveState --value "$unit")" = inactive
done
# Stop the operator and companion surfaces; no automatic worker start.
systemctl stop web-dashboard.service bot-dashboard-control.socket metis-telegram.socket metis-telegram.service
restore_old_surfaces(){
    if [[ "$(readlink "$ROOT/current")" == "versions/$OLD" ]]; then
        systemctl start bot-dashboard-control.socket web-dashboard.service metis-telegram.socket metis-telegram.service || true
    fi
}
trap restore_old_surfaces ERR
cd /opt/metis-bot
.venv/bin/python -EsB - "$SHA" "$OLD" <<'PY'
import sys,subprocess
from release_manager import Releases,ROOT
from maintenance_queue import Queue
from maintenance_vault import Vault
from maintenance_schema import LIMIT
sha,old=sys.argv[1:]
def backup():
    # Releases.switch calls this inside its existing locked, idle guard.
    subprocess.run(["/usr/bin/python3","-EsB",str(ROOT/"versions"/sha/"web/tools/trial_preflight.py")],check=True)
    return Vault().create()
q=Queue()
with q.lock():
    c=q.read()
    if c["active"]!=old or any(j["state"] in ("pending","running") for j in c["jobs"]):
        raise SystemExit("Catalog not idle")
    record=next(r for r in c["releases"] if r["sha"]==sha)
    backup=Releases().switch(sha,record,old,backup)
    c.update(active=sha,previous=old,backups=[backup,*c["backups"]][:LIMIT])
    q.write(c)
print("=== VERIFIED BACKUP AND RELEASE SWITCH ===")
PY
trap - ERR
# Require MFA before serving; old F07 cannot satisfy the preflight on rollback.
cat > /etc/systemd/system/web-dashboard.service.d/zz-mfa.conf <<'EOF'
[Service]
Environment=DASHBOARD_REQUIRE_MFA=1
ExecStartPre=/opt/bot-arbitrage-web/.web-venv/bin/python -EsB -c "from web.backend.settings import Settings; from web.backend.auth import AuthStore; s=Settings.from_env(); assert s.require_mfa; a=AuthStore(s.state,require_mfa=True); db=a.connect(); c=db.__enter__(); assert c.execute('SELECT 1 FROM mfa').fetchone(); db.__exit__(None,None,None)"
EOF
chmod 644 /etc/systemd/system/web-dashboard.service.d/zz-mfa.conf
systemctl daemon-reload
cd /opt/bot-arbitrage-web
runuser -u bot-dashboard -- .web-venv/bin/python -EsB -m web.backend.admin /var/lib/bot-dashboard --enroll-mfa
systemctl start bot-dashboard-control.socket web-dashboard.service
if [[ -f /etc/systemd/system/web-dashboard.service.d/zz-https.conf ]]; then
    url=https://bot.elvito.site:8765
    resolve=(--resolve bot.elvito.site:8765:127.0.0.1)
else
    url=http://127.0.0.1:8765
    resolve=()
fi
health=$(curl --noproxy '*' "${resolve[@]}" --retry 5 --retry-connrefused --max-time 10 -fsS "$url/api/v1/health")
printf '%s\n' "$health"
/usr/bin/python3 -EsB -c 'import json,sys; assert json.loads(sys.argv[1])["phase"]=="F08"' "$health"
[[ $(curl --noproxy '*' "${resolve[@]}" -sS --max-time 10 -o /dev/null -w '%{http_code}' "$url/api/v1/workers") == 401 ]]
systemctl start metis-telegram.socket metis-telegram.service
echo "=== F08 ACTIVATED (MFA REQUIRED) ==="
