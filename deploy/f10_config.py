"""Generate the root-only F10 reverse-proxy and firewall configuration."""
import ipaddress
import re
import secrets
import sys
from pathlib import Path

DOMAIN = "bot.elvito.site"
PORT = 8443
ROOT = Path("/etc/bot-dashboard-public")
TABLE = "bot_dashboard_f10"


def addresses(raw):
    networks = [ipaddress.IPv4Network(line.strip(), strict=True)
                for line in raw.splitlines() if line.strip()]
    if not 10 <= len(networks) <= 100 or any(
        not n.is_global or n.prefixlen < 12 or n.prefixlen > 28
        for n in networks
    ):
        raise ValueError("Unexpected Cloudflare IPv4 ranges")
    if any(n.overlaps(m) for i, n in enumerate(networks) for m in networks[:i]):
        raise ValueError("Overlapping Cloudflare IPv4 ranges")
    return networks


def render(raw, secret):
    networks = addresses(raw)
    if not re.fullmatch(r"[a-f0-9]{64}", secret):
        raise ValueError("Invalid origin key")
    trusted = "\n".join(f"    set_real_ip_from {n};" for n in networks)
    nginx = f"""user www-data;
worker_processes 1;
pid /run/bot-dashboard-public/nginx.pid;
error_log stderr crit;
events {{ worker_connections 128; }}
http {{
    # The origin map contains a 64-character hex key; 64-byte buckets cannot fit it.
    map_hash_bucket_size 128;
    access_log off;
    server_tokens off;
    client_body_temp_path /run/bot-dashboard-public/client;
    proxy_temp_path /run/bot-dashboard-public/proxy;
    client_max_body_size 8k;
    client_body_timeout 15s;
    client_header_timeout 15s;
    keepalive_timeout 15s;
    ssl_protocols TLSv1.2 TLSv1.3;
{trusted}
    real_ip_header CF-Connecting-IP;
    map $http_x_bot_origin_verify $origin_ok {{
        default 0;
        include {ROOT}/origin.map;
    }}
    map $uri $auth_limit_key {{
        default "";
        ~^/api/v1/auth/(login|reauth)/?$ $binary_remote_addr;
    }}
    limit_req_zone $auth_limit_key zone=bot_auth:1m rate=4r/m;
    limit_req_status 429;
    server {{
        listen 0.0.0.0:{PORT} ssl default_server;
        ssl_reject_handshake on;
    }}
    server {{
        listen 0.0.0.0:{PORT} ssl;
        server_name {DOMAIN};
        ssl_certificate /etc/letsencrypt/live/{DOMAIN}/fullchain.pem;
        ssl_certificate_key /etc/letsencrypt/live/{DOMAIN}/privkey.pem;
        if ($host != {DOMAIN}) {{ return 403; }}
        if ($origin_ok = 0) {{ return 403; }}
        location / {{
            limit_req zone=bot_auth burst=4 nodelay;
            proxy_pass https://127.0.0.1:8765;
            proxy_ssl_server_name on;
            proxy_ssl_name {DOMAIN};
            proxy_ssl_verify on;
            proxy_ssl_trusted_certificate /etc/ssl/certs/ca-certificates.crt;
            proxy_ssl_verify_depth 3;
            proxy_http_version 1.1;
            proxy_set_header Host {DOMAIN};
            proxy_set_header Connection "";
            proxy_set_header X-Forwarded-Proto https;
            proxy_set_header X-Forwarded-For "";
            proxy_set_header X-Real-IP "";
            proxy_set_header CF-Connecting-IP "";
            proxy_set_header X-Bot-Origin-Verify "";
            proxy_buffering off;
            proxy_read_timeout 120s;
        }}
    }}
}}
"""
    nft = f"""add table inet {TABLE}
flush table inet {TABLE}
table inet {TABLE} {{
    set cf4 {{
        type ipv4_addr
        flags interval
        elements = {{ {", ".join(map(str, networks))} }}
    }}
    chain input {{
        type filter hook input priority -10; policy accept;
        iifname "lo" tcp dport {PORT} accept
        ip saddr @cf4 tcp dport {PORT} accept
        tcp dport {PORT} drop
    }}
}}
"""
    return {"nginx.conf": nginx, "firewall.nft": nft,
            "origin.map": f'"{secret}" 1;\n', "origin-key": secret + "\n"}


def main():
    source = Path(sys.argv[1])
    configs = render(source.read_text(), secrets.token_hex(32))
    for name, content in configs.items():
        path = ROOT / name
        with path.open("x") as handle:
            handle.write(content)
        path.chmod(0o600)


if __name__ == "__main__":
    main()
