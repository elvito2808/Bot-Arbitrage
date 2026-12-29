# Bot-Arbitrage Web Dashboard (F07 maintenance views)

The dashboard is an independent, single-owner administrative process. F01
provides authentication, session revocation, basic audit, a compiled React UI
with 13 routes and a static worker capability catalog. F02 adds opt-in restricted worker lifecycle control through a local Unix
socket. The web process never imports trading adapters or directly invokes
systemctl. F03 adds stopped-only versioned configuration for five fixed scopes.
F04 adds live price observations, structured worker logs and connection controls.
F05 adds read-only Dashboard, Opportunities, Balances and Trade History, using the existing NetSwap engine decisions and managed journal records. See [financial data contract](contracts/finance.md).
F06 adds owner-only Telegram notification preferences, tracked fixed test requests and read-only Linux/systemd resource monitoring. See [operations contract](contracts/operations.md).
F07 adds the reviewed release catalog, owner-confirmed maintenance request queue, private backup/recovery and tested code-slot switching. Actual execution is local-owner-only; read [maintenance contract](contracts/maintenance.md) and [owner runbook](../deploy/MAINTENANCE.md).
Default development mode is disconnected. There is no
Analytics page and no simulated financial data in the UI.

## Local development/review, not production deployment

Use Python 3.12 and Node 24 (build only); the bot's original virtualenv and
requirements are unchanged. Install the exact locked dependency sets in an
isolated environment, from the repository root:

```bash
python3.12 -m venv .web-venv
.web-venv/bin/python -m pip install -r web/requirements.lock
cd web/frontend
npm ci
npm run build
cd ../..
```

Initialize a **new private** dashboard state directory as the intended
non-root operator. The provided command prompts for a hidden password (at
least 16 characters, not an exchange credential); it never overwrites an
existing owner. Choose your own password locally; do not send it in chat.

```bash
install -d -m 700 web/local-state
.web-venv/bin/python -m web.backend.admin "$(pwd)/web/local-state"
DASHBOARD_STATE_DIR="$(pwd)/web/local-state" \
DASHBOARD_ORIGIN=http://127.0.0.1:8765 \
.web-venv/bin/python -m web.backend
```

Open http://127.0.0.1:8765/ in a local browser. For a remote development host
use SSH local forwarding to the same loopback address, not an open firewall
port. Username: admin. Use the private password chosen above. The origin must
match exactly. The API is same-origin only. The development cookie is
non-Secure only for loopback HTTP; HTTPS deployment uses a Secure __Host-
cookie. The template unit is deliberately not included in the existing
installer. No production service or DNS setting should be changed yet.

## Tests

```bash
.venv/bin/python -B tools/run_offline_tests.py
.web-venv/bin/python -B web/tests/run_offline.py
.web-venv/bin/python -m pip check
cd web/frontend
npm run build
```

The two runners apply Linux seccomp. The web runner permits asyncio's local
socketpair but refuses socket/connect/bind/listen, so TestClient handles ASGI
without network services. The legacy runner is unchanged. Frontend build
requires no live RPC or exchange.
 
## Scope and known limitations

- F02 supports four independently observed units; the peer loops remain
  read-only. The lifecycle broker is disabled by default (DASHBOARD_CONTROL=0).
  The socket/service and peer templates are **not installed** by install.sh.
  See [lifecycle contract](contracts/lifecycle.md). Install and systemd acceptance
  on the actual Ubuntu host are deferred to F09. Do not expose this development
  dashboard publicly.
- The authenticated web owner can Start/Restart the selected managed Worker in
  its configured mode without additional verification, when a Normal host has
  already been locally provisioned and approved. Trial stays Dry-Run only.
  Stop is cooperative. Service state is not trading readiness.
  See [owner panel policy](../project/OWNER_PANEL_POLICY.md) for all refresh schedules
  and the last-known price, stored balance and completed trade display contracts.
- All pages are accessible after owner authentication; Dashboard, Workers,
  Configuration, Live Prices, Live Logs, Connections and Security are connected to the restricted APIs.
  See [telemetry contract](contracts/telemetry.md) for limitations and F09 probe/backup provisioning.
- F03 configuration is typed, backed up before each save/restore, and
  guarded by the lifecycle locks and stopped/reconciled state. A separate
  root-owned config directory template must be installed during F09; no
  credentials or full server data in configuration backups. See
  [configuration contract](contracts/configuration.md).
- Single owner, scrypt password hash, SHA-256 hashed random session IDs,
  absolute/idle expiry, server-side revocation, same-origin and CSRF checks,
  persistent global login-attempt limit, content/security headers, and no
  public API docs. MFA and full threat-model hardening are scheduled F08.
- No external listener, automatic service startup, deployment, DNS/TLS
  provisioning or order authorization. The sample systemd unit is an
  isolated template, not an installation command.
- User-facing labels are English to match the existing CLI.
