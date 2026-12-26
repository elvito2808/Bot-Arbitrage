#!/usr/bin/env bash
# Owner-local. Does not expose a public listener or modify Xray.
set -euo pipefail
umask 077
[[ $EUID -eq 0 ]] || { echo "Run as root"; exit 1; }
domain=bot.elvito.site
cert="/etc/letsencrypt/live/$domain"
dir=/etc/systemd/system/web-dashboard.service.d
out="$dir/zz-https.conf"
test -f "$cert/fullchain.pem"
test -f "$cert/privkey.pem"
openssl x509 -in "$cert/fullchain.pem" -noout -checkend 86400 -checkhost "$domain"
test "$(systemctl show -p ActiveState --value web-dashboard.service)" = active
test ! -e "$out"
install -d -m 755 "$dir"
rollback() {
    rm -f "$out"
    systemctl daemon-reload
    systemctl restart web-dashboard.service || true
    echo "HTTPS activation failed; previous listener restored if service restart succeeded." >&2
}
trap rollback ERR
cat > "$out" <<'EOF'
[Service]
Environment=DASHBOARD_ORIGIN=https://bot.elvito.site
LoadCredential=dashboard-cert:/etc/letsencrypt/live/bot.elvito.site/fullchain.pem
LoadCredential=dashboard-key:/etc/letsencrypt/live/bot.elvito.site/privkey.pem
ExecStart=
ExecStart=/opt/bot-arbitrage-web/.web-venv/bin/python -m uvicorn web.backend.app:create_app --factory --host 127.0.0.1 --port 8765 --no-proxy-headers --no-access-log --limit-concurrency 32 --timeout-keep-alive 5 --ssl-certfile %d/dashboard-cert --ssl-keyfile %d/dashboard-key
EOF
chmod 644 "$out"
systemctl daemon-reload
systemctl restart web-dashboard.service
curl --noproxy '*' --retry 5 --retry-connrefused --max-time 10 -fsS --resolve "$domain:8765:127.0.0.1" "https://$domain:8765/api/v1/health"
printf '\n'
code=$(curl --noproxy '*' -sS --max-time 10 --resolve "$domain:8765:127.0.0.1" -o /dev/null -w '%{http_code}' "https://$domain:8765/api/v1/workers")
if [[ "$code" != 401 ]]; then rollback; exit 1; fi
trap - ERR
echo "=== PRIVATE HTTPS VERIFIED ==="
