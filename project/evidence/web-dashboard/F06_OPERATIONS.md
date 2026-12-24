# F06 — Notifications and System Monitor

Date 2026-12-24. Development acceptance; actual Ubuntu deployment F09.
Parent d91c9b9d2e8e0b39f87b6c663dad349ba245f097, branch
feature/web-admin-dashboard, draft PR #23; no merge or deployment.

## Implemented

- Authenticated notification settings: automatic NetSwap alert enable and
  five event toggles, minimum severity, revision-safe atomic save, applied
  revision and queue observation. Existing Telegram owner credentials and
  command/retry behavior remain protected in the companion.
- Fixed manual test to the registered private owner, with durable request
  ID, expiry, persistent cooldown, at-most-one attempt, explicit sent /
  failed / unverified / expired outcomes. Delivery history filters event,
  importance and status; bounded metadata only; no message body or token.
- Actual Linux CPU, memory, swap, uptime, load, filesystem capacity and
  non-loopback network sample; fixed systemd service memory, accumulated CPU
  time, PID, tasks, restarts, uptime, result and state; sample timestamps.
  NTP indicator, current browser HTTPS transport, journal file metadata,
  recent structured worker warnings/errors and source coverage. No new
  network probes or process control. Read-only systemd resource accounting
  templates for F09.
- New operations schema, authentication, same-origin/CSRF, audit, revision
  and rate limits. No arbitrary recipient, message, path, command, unit name
  or raw error. See web/contracts/operations.md for explicit limitations.

## Validation

- Core Linux offline test runner: 416 tests.
- Web offline runner: 34 tests.
- Production frontend build and both pip checks: PASS.
- Six Chromium loopback fixtures, F01–F06: login/navigation/mobile/logout,
  workers, configuration, live telemetry, finance, notification setup,
  confirmation, test mailbox delivery with injected sender, cooldown,
  history filters, Linux host readings, service/error fixtures, mobile.
- No real Telegram send, live RPC/CEX, trade, VPS, DNS, production service
  changes or merge. Actual Telegram and Ubuntu/systemd/TLS acceptance F09.
