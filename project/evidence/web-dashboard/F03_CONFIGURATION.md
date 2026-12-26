# F03 — Configuration completion

Date 2026-12-23. Development gate PASS; deployment acceptance F09.
Branch feature/web-admin-dashboard, draft PR #23; parent
3f578fbf2e750cb66477fc594126ec8512d8c845. All changes remain on development branch.

Delivered:
- General defaults and four independent worker profiles, exact field types,
  decimal/precision constraints, explicit inherited vs saved/resolved values
  and protected settings, real engine consumers rather than placeholder form.
  82 typed scalar fields (80 ordinarily editable subject to prerequisites and
  2 fixed policy fields), plus pinned adapter identity displayed separately.
- Managed NetSwap source preserved; two routes, execution/timing/risk, reserve,
  allowance, logging, supported KuCoin client/REST settings. New peer Pair and
  scheduler/transport settings applied in each read-only worker on start.
- F02 shared lifecycle locks plus NetSwap journal/service ownership; stopped
  only for edits/restore (clear reboot intent); manual backup while active;
  per-scope atomic writes and durable previous public settings archives,
  content hash, history pagination, preview/diff, rollback, strict version
  and stale lifecycle revision checks. Neither save nor restore starts services.
- Separate UI scopes, inherited values, review/cancel/confirm flow, version
  history, backup, restore, locked fields, error and stale handling. No private
  keys, credentials, RPC override URL, journals or balances in config history.
- Contract and F00 register disposition: web/contracts/configuration.md.
  Deliberate fixed/pending settings enumerated there. General defaults affect
  peers; NetSwap shared controls are within its own scope. Connection secrets
  and additional transport/OS/security controls remain protected or later
  phase; this is versioned configuration backup, not whole server backup.

## Local verification

| Command/check | Result |
|---|---|
| .venv/bin/python -B tools/run_offline_tests.py | 385/385, 21.883s, PASS (13 additional tests; seccomp no socket/socketpair) |
| .web-venv/bin/python -B web/tests/run_offline.py | 24/24, 7.991s PASS (5 additional tests; offline) |
| both pip checks | no broken requirements |
| npm run build | TypeScript/Vite PASS |
| DASHBOARD_TEST_CHROMIUM=/tmp/chromium python -m web.tests.browser_configuration | PASS, real API/store with isolated config files/fake units: all five scopes, inheritance/override, backup, cancel, save, preview, restore, mode lock, audit, mobile |
| F02 browser lifecycle regression | PASS |
| F01 browser navigation regression | PASS, 13 routes |
| Live service, RPC, CEX, orders, production DNS/VPS | None |

Tests include engine parsing and client propagation, inherited setting changes,
atomic write failure, invalid range/precision, symlinks/duplicate JSON/NaN,
corrupt archive, history pagination, stale config and lifecycle tokens,
blocked active/boot intent/reconciliation guard, independent workers, no
account on peer quotes, disabled peer no read, exact public API and audit,
secret rejection, ambiguous no retry. Browser fixture used existing local
dependency sets and temporary loopback HTTP; no target server connection.
The actual Ubuntu dirs/ownership/systemd sandbox/socket and applied runtime
observations are not accepted yet. Peer applied configuration version is
published for F04. NetSwap runtime applied-version telemetry remains pending.
Next: F04 Live Prices, Live Logs and Connections.
