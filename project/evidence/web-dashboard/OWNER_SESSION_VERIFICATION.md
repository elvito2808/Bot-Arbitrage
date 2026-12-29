# Owner-approved session verification correction

Date: 2026-12-29 (owner session). Baseline reviewed main
`6557311e26d2ebbdfe4e3135fce44b5164373f02`; last observed VPS runtime
`1352dc8f2d1fb78acb4549bb030c06bc5e62b038`.

## Scope

Owner reported a five-minute verification expiry blocked starting a Worker,
then explicitly requested that no separate Verify timeout or repeated
verification apply during an authenticated session and authorized preparation
of an updated server release. The prior five-minute step-up requirement
is superseded by this owner decision. No other access or trading policy
change is authorized.

- Protected actions use the existing authenticated session and CSRF validation;
  no independent expiry comparison or HTTP 428 challenge. The Security UI
  no longer has the Verify form or countdown, and no redirect to verification.
- Existing login password + TOTP, replay prevention, idle and absolute
  login-session expiration, revocation, secure cookies, rate limits, exact
  Origin, CSRF, audit, revision checks and broker restrictions remain.
- No migration or deletion of the credential database. Retain the existing
  persisted session_security MFA proof and optional old reauth endpoint for
  compatibility with already-installed F10 proxy checks and older clients.
  The endpoint is not required by the dashboard and grants no separate window.
- No change to NetSwap/QuickSwap logic, shared pricing, permissions,
  deployment controls, local-only Normal authorization or trial guard.

## Verification

| Local gate | Result |
|---|---|
| Core offline runner | 517/517 PASS |
| Web offline runner | 47/47 PASS |
| Python dependency checks | PASS |
| TypeScript/Vite production frontend build | PASS |
| Shell syntax, Git whitespace | PASS |

New MFA tests exercise broker dispatch at the previous five-minute
boundary and later, settings mutation, persisted session after app restart,
missing/wrong CSRF, wrong origin, missing MFA proof, unchanged idle and
absolute session expiry, logout and optional backward-compatible reauth
with replay checks. No real service or order is started. Browser regression
source updated to assert no Verify form; a usable local Chromium binary is
not installed, so a rendered browser run is pending the owner VPS check.
All release security/permission and offline gates remain mandatory on VPS.

## Handoff

Use the existing update-main.sh immutable-release procedure, exact reviewed
main SHA, safe stopped workers, explicit ACTIVATE and owner-supplied result.
No direct VPS action, Normal activation, credentials or slot cleanup.
After switch, reload the panel, sign in with MFA if required, verify that
Security no longer has a separate Verify form, and operate the shared
Dry-Run Worker without additional verification while the session is valid.
Owner's successful installation and actual Dry-Run behavior remain pending.
