#!/usr/bin/env bash
# VPS owner-local deployment. Never changes release pointers, Xray or worker state.
set -euo pipefail
umask 077
[[ $EUID -eq 0 ]] || { echo "Run as root"; exit 1; }
cd "$(dirname "$0")"
exec 9>/run/bot-dashboard-f10-install.lock
flock -n 9
domain=bot.elvito.site
cfg=/etc/bot-dashboard-public
units=/etc/systemd/system
fw=bot-dashboard-public-firewall.service
proxy=bot-dashboard-public-proxy.service
cert=/etc/letsencrypt/live/$domain
fail() { echo "$*" >&2; exit 1; }
[[ ! -e "$cfg" && ! -e "$units/$fw" && ! -e "$units/$proxy" ]] || fail "F10 already staged; inspect existing services, do not overwrite."
[[ -z "$(ss -H -ltn 'sport = :8443')" ]] || fail "Port 8443 is occupied; no changes made."
systemctl is-active --quiet web-dashboard.service
systemctl is-active --quiet bot-dashboard-control.socket
test -f /etc/systemd/system/metis-bot.service.d/99-trial-safety.conf
# Check effective service settings, not merely the existence of drop-ins.
systemctl show -p Environment --value web-dashboard.service | grep -qw 'DASHBOARD_REQUIRE_MFA=1'
systemctl show -p Environment --value web-dashboard.service | grep -qw "DASHBOARD_ORIGIN=https://$domain"
python3 - <<'PY'
import json
from pathlib import Path
assert json.loads(Path("/etc/metis-bot/service.json").read_text())["mode"] == "Dry-Run"
p = Path("/etc/metis-bot/approved-mode")
assert not p.exists() or p.read_text().strip() == "Dry-Run"
PY
test "$(ss -H -ltn 'sport = :8765' | awk '{print $4}')" = "127.0.0.1:8765"
openssl x509 -in "$cert/fullchain.pem" -noout -checkend 604800 -checkhost "$domain"
status=$(curl --noproxy '*' -sS --max-time 10 --resolve "$domain:8765:127.0.0.1" -o /dev/null -w '%{http_code}' "https://$domain:8765/api/v1/workers")
test "$status" = 401
# Don't let apt start the default nginx listener or nftables service.
packages=()
new_units=()
if ! command -v nginx >/dev/null; then packages+=(nginx); new_units+=(nginx.service); fi
if ! command -v nft >/dev/null; then packages+=(nftables); new_units+=(nftables.service); fi
if (( ${#packages[@]} )); then
    test ! -e /usr/sbin/policy-rc.d || fail "Existing package startup policy; install nginx and nftables safely before retrying."
    (set -e
     trap 'rm -f /usr/sbin/policy-rc.d' EXIT
     (set -o noclobber; printf '#!/bin/sh\nexit 101\n' > /usr/sbin/policy-rc.d)
     chmod 755 /usr/sbin/policy-rc.d
     apt-get update
     apt-get install -y --no-install-recommends "${packages[@]}"
     # Avoid default listeners or a default firewall flush at the next boot.
     systemctl disable "${new_units[@]}"
    )
fi
# Never take over another firewall table or listener.
if nft list table inet bot_dashboard_f10 >/dev/null 2>&1; then fail "Existing F10 firewall table; review manually."; fi
test -z "$(ss -H -ltn 'sport = :8443')"
tmp=$(mktemp)
# Only remove resources created by this installation. No existing service is restarted.
rollback() {
    systemctl disable --now "$proxy" >/dev/null 2>&1 || true
    if ! systemctl is-active --quiet "$proxy"; then
        systemctl stop "$fw" >/dev/null 2>&1 || true
        nft delete table inet bot_dashboard_f10 2>/dev/null || true
        rm -f "$units/$fw" "$units/$proxy"
        rm -rf "$cfg"
        systemctl daemon-reload || true
    fi
    rm -f "$tmp"
    echo "F10 failed; private dashboard unchanged. Review output." >&2
}
trap rollback ERR
curl --noproxy '*' --proto '=https' --tlsv1.2 --max-time 20 -fsS https://www.cloudflare.com/ips-v4 -o "$tmp"
install -d -m 700 "$cfg"
python3 -B f10_config.py "$tmp"
rm -f "$tmp"
cat > "$units/$fw" <<EOF
[Unit]
Description=Bot dashboard F10 dedicated origin firewall
Before=$proxy
After=network.target

[Service]
Type=oneshot
ExecStart=/usr/sbin/nft -f $cfg/firewall.nft
RemainAfterExit=yes
EOF
cat > "$units/$proxy" <<EOF
[Unit]
Description=Bot dashboard F10 isolated HTTPS reverse proxy
Requires=$fw web-dashboard.service
After=$fw web-dashboard.service

[Service]
Type=simple
RuntimeDirectory=bot-dashboard-public
RuntimeDirectoryMode=0755
ExecStartPre=/usr/sbin/nft list table inet bot_dashboard_f10
ExecStartPre=/usr/sbin/nginx -t -c $cfg/nginx.conf
ExecStart=/usr/sbin/nginx -c $cfg/nginx.conf -g 'daemon off;'
ExecReload=/usr/sbin/nginx -c $cfg/nginx.conf -s reload
Restart=on-failure
RestartSec=5
NoNewPrivileges=yes
ProtectHome=yes
PrivateTmp=yes

[Install]
WantedBy=multi-user.target
EOF
chmod 644 "$units/$fw" "$units/$proxy"
nft -c -f "$cfg/firewall.nft"
systemctl daemon-reload
systemctl start "$proxy"
# Local TLS smoke test. Secret is read in-process, never passed in argv.
python3 - <<'PY'
import http.client, ssl, socket, time
from pathlib import Path
key = Path("/etc/bot-dashboard-public/origin-key").read_text().strip()
class Local(http.client.HTTPSConnection):
    def connect(self):
        raw = socket.create_connection(("127.0.0.1",8443),timeout=10)
        self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
def check(path, expected, headers, method="GET"):
    for attempt in range(10):
        try:
            client = Local("bot.elvito.site",8443,timeout=10,context=ssl.create_default_context())
            client.request(method,path,body='{"password":"synthetic"}' if method=="POST" else None,headers=headers)
            response = client.getresponse()
            response.read()
            client.close()
            assert response.status == expected, (path, response.status, expected)
            return
        except ConnectionRefusedError:
            if attempt == 9: raise
            time.sleep(1)
check("/api/v1/health",403,{})
check("/api/v1/health",403,{"X-Bot-Origin-Verify":"invalid"})
check("/api/v1/health",200,{"X-Bot-Origin-Verify":key})
check("/api/v1/workers",401,{"X-Bot-Origin-Verify":key})
check("/api/v1/auth/session",401,{"X-Bot-Origin-Verify":key})
# An unauthenticated reauth request cannot consume app password attempts.
headers = {"X-Bot-Origin-Verify":key, "Origin":"https://bot.elvito.site", "Content-Type":"application/json"}
for _ in range(5):
    check("/api/v1/auth/reauth",401,headers,"POST")
check("/api/v1/auth/reauth",429,headers,"POST")
print("Origin TLS, secret rejection, unauthenticated API rejection, rate limiting: PASS")
PY
systemctl enable "$proxy"
trap - ERR
echo "=== F10 ORIGIN READY — CLOUDFLARE CONFIGURATION REQUIRED ==="
echo "Read the origin key privately with: sudo cat $cfg/origin-key"
echo "Never send this key in chat. Existing SSH route remains unchanged."
