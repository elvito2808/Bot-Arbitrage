# F07 — Updates & Backup

Date 2026-12-24. Development acceptance; actual Ubuntu deployment F09.
Parent 2ea3516686b45f6e2bc33aff1b21a0d122fa9c21, branch
feature/web-admin-dashboard / draft PR #23; no merge or deployment.

- Authenticated repository SHA/version comparison, revisioned one-at-a-time
  maintenance request/cancel with explicit browser confirmation and audit;
  display test gates, private backup metadata, rollback candidate and history.
  No browser shell, remote URL, path, archive download or install endpoint.
- Owner-local exact-ID confirmation and fixed repository branch check;
  unprivileged clean reviewed Git archive preparation, offline caches,
  separate root-sealed bot/web trees and digest. Fixed non-root systemd
  sandbox test pipeline (core in both runtimes, web, pip checks, reproducible
  frontend build) and content fingerprint gate. No production install from
  existing installer. F09 must provision and validate actual release aliases,
  dedicated account, sandbox, and remote access.
- Root-only backup after idle/reconciled guard: fixed config/credentials,
  state/journals, selected managed unit files, hashes and SQLite checks of
  copies. No boot marker/locks, no arbitrary path or whole host archive.
  Recovery is isolated and verified, never rewinds current journals.
- Actual temporary version pointer switch and code-only rollback require
  tested fingerprint, expected active version, all services quiescent,
  verified backup and local confirmation. Crash/ambiguous outcome handled
  by explicit reconciliation, no retry and no auto-start. 
- Local-only execution is deliberate: requests are made/confirmed in web,
  owner execution is a separate trusted terminal step. No production
  stop/start, update, backup or real account data read during development.
  See web/contracts/maintenance.md and deploy/MAINTENANCE.md.

## Validation

- Core offline runner: 426 tests.
- Web offline runner: 36 tests.
- Vite production build and both pip checks: PASS.
- Seven loopback Chromium fixtures F01–F07: login/navigation/mobile/logout,
  lifecycle, configuration, price/log/connection telemetry, financial
  views, notification/system operations, maintenance catalog, explicit
  confirmation/cancel and request-only rollback/recovery.
- Actual temporary SQLite recovery checked against modified live fixture,
  verified private backup, backup tamper/missing journal checks, actual
  atomic temporary release pointer rollback, denied active-unit guard,
  failed test/changed artifact/backup failure block switch.
- Candidate runner and remote check injected in release fixture; actual
  repository/network and Ubuntu systemd sandbox/activation remain F09.
