# F01 — Web Dashboard Foundation
2026-12-23 | Agent 0 | Development milestone
Baseline d660cb53d49c005a7c5f98b794df4cabba25a45e. Separate branch feature/web-admin-dashboard, no merge. Owner accepted recommendations (Q-F00-01) and delegated implementation. No production operations or real orders.

## Change and scope
- New independent web/ project: FastAPI backend, compiled React/TypeScript/Tailwind 13 routes, local-only Uvicorn, SQLite dashboard owner/session/auth audit state, CSRF and same-origin, rate limit, security response headers.
- A static four-worker catalog with explicitly unknown observed status; no fake financial values. No engine imports, new lifecycle controls or write APIs to trading state. Other panels show unavailable until respective milestones.
- Separate Python exact-version lock, npm package-lock, build and lint/typecheck. No modification of original engine dependencies, CLI, services, installer or journal.
- Local non-root service example, not installed. No password seed or production credentials. Local provisioning refuses overwrite.
- English UI consistent with CLI; no Analytics page. F08 retains MFA, MFA recovery, full audit/privilege and full browser acceptance gates.

## Evidence
- Core: existing seccomp runner — 351 tests in 14.008s, OK.
- Web: separate seccomp runner denies socket/connect/bind/listen — 12 tests in 2.970s, OK. Checks unauthorized request, same-origin, session/CSRF/revocation, expiry, persistent login rate limit, non-echo of test secret, CSP, body limit, catalog/13 routes and owner protection. TestClient emits deprecation warning about httpx; behavior passed.
- Python web pip check: No broken requirements found. Frontend npm build + TypeScript pass; npm audit --omit=dev reported 0 known vulnerabilities in runtime package set at test time (not a security guarantee).
- Local Uvicorn HTTP health responded. Chromium wrapper executable absent and CDN download denied; fallback Chromium from pinned npm registry package in temporary directory successfully ran Playwright smoke: actual login, all 13 panel navigation, mobile 390px no page-wide overflow, logout and no page errors. Inspected desktop/mobile screenshots (not published). Full functional browser acceptance remains F08.
- No live data, DNS, VPS, service install or network requests to trading providers. All ASGI tests in local fixture state; dependency registry access for packages/audit only.
- Future F02: shared safe operator lifecycle adapter; existing host financial lock untouched, per-read-only-worker isolation, no new Normal/order flow.


Status: PASS — F01 foundation gate satisfied; F02 remains next.
- Git tree audit corrected F00 counts: exact base tree 186 tracked blobs; 134
  locally present (133 unchanged blob hashes and .gitignore intentionally
  amended); 52 missing local historical Markdown files all retained in Git.
  The new tree was built on the full base tree; no deletion or mutation of
  existing engine files.
