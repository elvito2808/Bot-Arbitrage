# F04 — Live Prices, Live Logs, Connections

Date 2026-12-24. Development acceptance; actual Ubuntu deployment F09.
Parent 6984e1814418e40450ac2ddb0f512a5a981af286, branch
feature/web-admin-dashboard / draft PR #23; no merge or deployment.

## Implemented

- Four actual worker observation sources, strict bounded projections and active
  invocation/effective settings/expiry gate. NetSwap reserve formula is not a
  Router comparison; peer quotes use existing Router-matched output. Actual
  exact-volume KuCoin gross depth when the NetSwap engine reports it. Prices
  are displayed as native token units, no independent parity/contract research.
  Reserve-spot effective deviation including pool fee is derived only from
  existing observations. Quote duration is aggregate, not a split RPC/compute
  measurement. Network/KuCoin fees not separately invented.
- Structured per-worker events with 160-entry rolling persistence and four
  40-event pages; multiple worker selection, level/search/time filters, pause,
  scrolling, reconnect and filtered CSV. No raw log strings, provider URLs,
  order/account data or credential export. Publication asynchronous/best effort
  for NetSwap; stale observations fail closed.
- Engine RPC/KuCoin health, companion Telegram polling health, fixed public RPC
  chain/head and KuCoin time probes with per-worker rate limits; limited
  reason codes, latency, timestamps, stale/unknown. Telegram is passive,
  not a message-send test. Existing managed Normal startup Spot/account-read
  verification status only; no dashboard private credential test.
- Root-local optional backup RPC and stopped-only explicit slot selection, shared
  lifecycle lock/revision, NetSwap journal guard. No browser URL input, silent
  failover, start or trading mutation. New probe units run under separate
  unprivileged UIDs and exclude trading state/credentials. F09 must provision
  UIDs/groups, local endpoints, unit files and validate actual permissions.
- Owner-only API, CSRF/origin, audit of connection actions, strict schema,
  fixed allowlists, file ownership/no symlink, exact bounded Unix protocol.
  Default disabled control remains. 3-second local polling (not WebSocket/SSE)
  with reconnect and independent expiry handling.

## Local verification

| Check | Result |
|---|---|
| core offline | 401 tests PASS (16 more than F03) |
| web offline | 28 tests PASS (4 more than F03) |
| both pip checks | no broken requirements |
| TypeScript/Vite | build PASS |
| F04 browser / real API / explicitly fixture observations | PASS: quotes, expiry and outage/reconnect, filter, pause, CSV, connection action and mobile |
| F01/F02/F03 browser regression | all PASS |
| real VPS, systemd, provider traffic, orders, DNS | not exercised |

Tests cover original engine quote values, units, stale/previous invocation and
config mismatch, invalid/malformed secret-bearing projections, rate limits,
public probe method allowlist/wrong chain, stopped-only RPC selection, failed
journal guard, no silent fallback, audit/CSRF/origin/auth, bounded history and
strict file ownership/permissions. Browser harness uses loopback only and
explicit fixtures; neither live quote nor real provider test is claimed.
See web/contracts/telemetry.md for F09 provisioning and known limitations.
Next F05: Dashboard, Opportunities, Balances, Trade History.
