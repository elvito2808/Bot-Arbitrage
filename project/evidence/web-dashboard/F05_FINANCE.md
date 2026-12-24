# F05 — Dashboard, Opportunities, Balances, Trade History

Date 2026-12-24. Development acceptance; actual Ubuntu deployment F09.
Parent 0d8cccafbeaa711795598e7c0dc3a7d27f2543f4, branch
feature/web-admin-dashboard / draft PR #23; no merge or deployment.

## Implemented
- Dashboard: existing lifecycle statuses plus live decisions, balances,
  separate hypothetical/real P&L, latest records, F04 health and events.
- Opportunities: both actual engine directions, threshold, funding, gross
  prices, spread and costs when available, Normal policy floors, explicit
  candidate/blocked/admitted/hypothetical-fill states and expiry. No independent
  wallet/exchange requests and no changes to trading policy.
- Balances: mode-isolated live frames, protected METIS reserve and shortage,
  exact asset units, KuCoin available and held, history and persisted paper
  inventory. No aggregate USD estimate, transfer, per-route invented allocation.
- Journal history: actual separate SQLite ledgers, filters, pagination, status
  including unresolved and failed actions, recorded volume, cash, fees, P&L,
  timestamps where known, durable transaction hash / reconciled order ID,
  filtered CSV with explicit cap. New timestamp table is additive;
  legacy records have unknown dates. No historical estimates invented.
- Authenticated GET-only endpoints and bounded validated broker output;
  no raw credentials, account IDs, paths, SQL or dispatch operations.
  See web/contracts/finance.md for bounds and limitations.

## Validation (offline / loopback only)
- Core offline runner: 408 tests.
- Web offline runner: 31 tests.
- Vite production build and both pip checks: PASS.
- Chromium loopback: F01 navigation/login/mobile/logout; F02 controls;
  F03 configuration; F04 telemetry; F05 finance with SQLite fixtures, exact
  balances/P&L, direction/status filters, mode separation, trade details, CSV,
  and mobile layout: PASS.
- No live RPC, exchange, Telegram, trading, VPS, DNS or production changes.
  Real systemd and actual current journal compatibility remain F09 acceptance.
