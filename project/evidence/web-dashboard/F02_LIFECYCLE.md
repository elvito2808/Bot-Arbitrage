# F02 completion — worker lifecycle and independent read-only loops

Date: 2026-12-23. Development gate PASS; deployment acceptance deferred F09.
Predecessor: 1d5e5dc07d3b519a51429b4c0d50a54d1cd14dd5 on
feature/web-admin-dashboard, draft PR #23. The prior checkpoint
F02_READ_ONLY_PEERS.md remains historical evidence.

## Delivered

- Four-unit fixed registry, bounded root broker and opt-in unprivileged
  client. Actual systemd observations (when deployed), not simulated data.
- Independent read-only peer processes with atomic expiring quotes,
  per-worker locks, start/stop/restart and boot intent.
- NetSwap reuses the established cooperative stop, CLI Dry-Run preflight,
  journal/ownership lock, existing approved-mode and reboot marker.
  Normal cannot be selected/started/restarted via web. Running Normal can
  be stopped safely. Fixed root-owned shared lifecycle lock extends to the
  installed CLI, Telegram and boot resume, with fail-closed contention.
- Authenticated API, strict schema + CSRF/origin, before/after audit,
  stale revision rejection and verified postconditions. No retry on
  ambiguity. React Worker and Dashboard views, explicit confirmation,
  PID/uptime/mode/intent and outcome; unknown values remain unknown.
- Deployment templates not installed; DASHBOARD_CONTROL=0 default.
  Other panels retain honest unavailable data; no order endpoint.

## Verified locally

Python 3.12.16; Node 24.24.0; Linux development environment, not target VPS.

| Command/check | Result |
|---|---|
| .venv/bin/python -B tools/run_offline_tests.py | 372/372 PASS (15.709s); seccomp no socket/socketpair |
| .web-venv/bin/python -B web/tests/run_offline.py | 19/19 PASS (6.041s); no network connections |
| Both virtualenv pip check | No broken requirements found |
| npm run build | TypeScript/Vite PASS |
| DASHBOARD_TEST_CHROMIUM=/tmp/chromium python -m web.tests.browser_control | PASS: login, cancel, peer enable on boot/start/restart/safe stop, other peer unchanged, Normal web start absent, audit, mobile width and no page errors |
| F01 browser regression (disconnected) | PASS: login, all 13 routes, mobile width and logout |
| systemd-analyze verify (temporary templates) | Target /opt/metis-bot executable absent; not target-system acceptance |
| Production/DNS/exchange/RPC operations | None |

Browser test uses temporary loopback fixture and real API/broker logic,
not real systemd or RPC. Local runtime is not booted under systemd; the socket
unit, runtime permissions, target unit state and actual reboot recovery must
be accepted on the Ubuntu host during F09 before any public exposure. No
claim of verified production operation. No merge or deployment. F03 begins
configuration schema, full setting inventory, atomic versioning, rollback
and redaction, using F00 register and this shared lock.
