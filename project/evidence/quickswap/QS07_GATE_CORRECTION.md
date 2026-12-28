# QS07 — isolate the actual VPS release test gate

Date: 2026-12-29 (owner session). Scope: correction of the approved QS07
Dry-Run release, not approval of live deployment or Normal trading.

## Evidence and diagnosis

Owner ran the reviewed candidate
`8fff8fa5bd81bf4a659dc003638128205c1453f9` (tree
`a7d4b0b2d4cd3d5958e7f397e1ac2150bf8762f5`) on the VPS. The release
gate ran 515 core tests in 61.749 s, with 15 failures and 12 errors.
The reported test record was core=fail, web=not_run,
core_dependencies=not_run, web_dependencies=not_run, frontend=not_run.
The gate stopped before ACTIVATE. No subsequent active pointer is inferred.

The existing systemd sandbox correctly denies installed configuration,
state and control paths. Legacy test fixtures accidentally called shared
selection, RPC slot/backup, history compatibility, notification and
telemetry readers against absolute installed paths. On a clean developer
host absent files previously masked these dependencies. On the VPS the
same reads produced PermissionError and correctly denied operations.
This is a defect in the tests' isolation and the previous local verification,
not evidence that the actual VPS permissions should be opened up.

## Corrections

- Isolate legacy selection, RPC slots/endpoints, status/telemetry, notifications,
  and maintenance journals using temporary or synthetic fixture inputs.
  Settings tests still exercise actual shared selection on fixture data.
- Keep production permission errors fail-closed. No fallback to legacy on
  a denied settings read, no changes to systemd, access modes, deployment
  controls or the approved trading policy. Expose a notification request
  directory constant solely for test injection, with the same runtime path.
- Add a test-runner-only host-path tripwire to both offline runners,
  blocking and recording absolute installed-path accesses through Python
  audit events and common metadata APIs. Fail the runner on any recorded
  attempts, including caught exceptions. It also exposed additional hidden
  reads which were corrected. The tripwire is not an OS sandbox and does
  not replace systemd/seccomp; subprocess and other OS-level protection
  remain the responsibility of the existing gate.
- New regression tests check denied shared reads stay denied and the
  tripwire rejects installed config and SQLite accesses before reading them.

## Local verification

| Gate | Result |
| --- | --- |
| Core offline runner | 517/517 PASS |
| Web offline runner | 44/44 PASS |
| Installed-path tripwire | No recorded accesses in either final run |
| Python dependency checks | PASS, both local environments |
| Frontend TypeScript/Vite production build | PASS |
| Git whitespace and shell syntax | PASS |

561 distinct test cases. Initial tripwire runs identified host leaks and a
fixture ownership issue; these were corrected. An intermediate regression
test assertion was corrected to compare distinct blocked paths rather than
their deduplicated occurrence count. Final runs succeeded. All tests are
offline/synthetic; no wallet signing, CEX orders or actual private reads.

## Handoff

Publish by a new topic branch and reviewed PR to unchanged protected main.
Verify the exact merged tree against the locally tested tree. Provide the
owner the exact new main SHA for the existing update-main.sh path. Do not
reuse or remove the failed immutable slot. Keep the existing trial guard
and credentials isolated. The owner must see the actual VPS tests PASS before
typing ACTIVATE, follow the stop/boot-disable requirements, and send
sanitized status. Live login and both Worker Dry-Run acceptance are pending.
No Normal activation or real trades.
