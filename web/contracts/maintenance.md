# F07 — Updates and backup

The dashboard uses an authenticated bounded **maintenance request queue**.
GET /api/v1/maintenance displays public catalog metadata; POST
/maintenance/request and /maintenance/cancel require same-origin JSON, CSRF,
audit, explicit confirmation and optimistic revision. One pending/running
request at a time; last 20 releases, backups and jobs visible. The private
artifacts are not deleted by catalog retention. Requests are not execution:
the browser/broker cannot access a vault, execute shell, inspect private
credentials, stop itself, run an installer or change a code pointer. A local
owner executes and confirms the exact request ID; no unattended installer
or background retry. This is intentionally a maintenance boundary until
F09 actual deployment and F08 security acceptance.

## Actions

- Check: owner-local fixed Git ls-remote for the reviewed repository and
  feature/web-admin-dashboard branch, no browser URL/token/path, no git pull.
  Catalog shows last successful SHA/time and a link to repository changes.
  The remote must be readable from the owner host; no credentials are supplied
  by the dashboard. Unavailable remote fails closed; old check is labelled.
- Stage: tools/prepare_release.py, run only as unprivileged dedicated builder
  on an empty final slot from the clean owner-reviewed exact Git SHA/branch.
  Git archive only, ordinary tracked files (no symlinks, Git config,
  credentials, local env). Runtime bot subset and separate full web source.
  Offline pip/Node caches, separate virtualenvs, npm ci and frontend build.
  Owner seals the final slot root-owned and non-writable after the builder
  exits. The owner verifies commit provenance before preparation; the
  fingerprint attests sealed content, not a remote signing authority.
- Test: runs both core interpreters' offline regression, web ASGI offline
  runner, pip check in all three environments, and a fresh isolated frontend
  build compared byte-for-byte to the prepared distribution. Fixed argv
  under a dedicated non-root systemd transient unit with private network,
  protected filesystem/home, denied live sockets and credentials,
  resource/time limits. No candidate code executes as root in the test
  runner. A sealed tree fingerprint covers regular files, permissions and
  vetted symlinks, checks matching runtime and tested sources, and is
  recalculated before/after tests and again before switching. Failures are
  explicit, later steps not run, no raw command logs in web.
- Backup: root-local, after all fixed installed workers, probes, resume,
  Telegram and web/control units are verified inactive with no queued jobs.
  Holds shared lifecycle locks and existing NetSwap execution ownership /
  reconciled journal guard. Never automatically stops, force-kills, restarts
  or changes reboot intent. Fixed managed configuration/state directories
  (including existing private credentials, Telegram, web auth and config
  history, peer/probe state), selected managed unit/drop-in/tmpfiles/polkit
  files and CLI wrapper; no checkout, runtime locks/boot marker, whole host
  image, unrelated system files or release-vault recursion. Normal journals
  must match the standard paths and both must exist. Copy ordinary files,
  hash bytes, record original ownership/mode, check SQLite copies in isolated
  temporary paths, durable manifest + atomic private directory publication.
  Limit 20,000 files / 8 GiB. Root-only mode 0700/0600; plaintext on local
  protected disk, not encrypted offsite backup. Do not copy outside the
  host without approved encryption/key management. No archive bytes, private
  paths, filenames, account identity or secrets exposed by HTTP.
- Recovery: validates stored hashes, file ownership, paths, count, byte
  limit and SQLite copies, creates a **separate root-only recovery directory**
  with preserved metadata; no live overwrite, no restore of stale wallet
  order identities, sessions or boot intent. Testable recovery is complete;
  applying any recovered state to production is a separately reviewed owner
  incident procedure, especially financial journals.
- Activate/rollback: only a passed, matching sealed version record, after
  safe idle/reconciliation and verified private backup. A single atomic
  current symlink selects the immutable slot. No start, no data/schema
  downgrade and no history rewrite. Rollback selects only the previous
  recorded code release and retains current data; compatibility must be
  owner-reviewed. If pointer or catalog outcome is ambiguous, explicit local
  reconcile marks outcome unverified and records observed pointer without
  retrying or changing it.

## Deployment gate

Legacy /opt/metis-bot in-place installer is deliberately not called by F07.
F09 must provision the separate versioned layout, dedicated builder/test
account, root-only storage, fixed systemd units, and prove that the stopped
guard, sandbox, aliases, backup paths and actual runtime code all work. The
local CLI refuses switching if /opt/metis-bot and /opt/bot-arbitrage-web are
not the expected separate aliases. No layout migration is performed here.
See deploy/MAINTENANCE.md. Full systemd test and actual remote check remain
F09; development uses real temporary backup/restore and symlink switch,
injected isolated-test runner and loopback browser, never production.
