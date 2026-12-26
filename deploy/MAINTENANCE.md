# F07 local owner maintenance runbook

Development only until F09. Do not run these commands against the currently
installed VPS yet. F09 will provision the account, directories, unit templates
and verify the actual Ubuntu layout. This is a safe alternative to in-place
git pull/install from a browser. No unattended update service is enabled.

## Owner review and request flow

Use Updates & Backup in the authenticated dashboard to create a request,
review the full SHA/target and confirm. The panel displays a request ID;
pending requests can be cancelled. Review the request from the trusted
installed application root. The following is an example of the exact-ID
local confirmation; use the actual ID displayed by the panel.

```sh
cd /opt/metis-bot
sudo /opt/metis-bot/.venv/bin/python -EsB -m maintenance_admin list
# Exact pending ID, not arbitrary shell or path
read -r -p 'Reviewed maintenance request ID: ' request
sudo /opt/metis-bot/.venv/bin/python -EsB -m maintenance_admin execute "$request" --confirm "$request"
```

Check asks the fixed repository for its branch HEAD; it does not fetch into or
alter the runtime. Test needs the prepared slot first. If the check fails
(authentication, DNS, rate-limit, missing branch), no new upstream SHA is
asserted. Review the full checked commit and GitHub diff independently.
The browser reports queued requests and local outcomes, not successful
execution on request acceptance.

## Prepare a separate reviewed candidate

F09 provisions the dedicated unprivileged bot-release-test account without
access to production credentials/group privileges, and root-owned directories:
`/opt/bot-arbitrage-releases/versions` (0755),
`/var/lib/bot-dashboard-maintenance` and `/var/lib/bot-release-vault` (0700).
Use a separate reviewed checkout and locally prepared Python wheelhouse and npm
cache. Download dependencies only as the unprivileged owner/builder, never
via a root process executing candidate code. Pin reviewed SHA from the
verified GitHub PR/branch and verify checkout HEAD and clean status.
The source copy is from git archive and does not contain local secrets. Build
dependencies are resolved before the offline gate; all actual slot contents
are subsequently hashed. A release must have two separate runtime trees:
`bot/` and `web/`, each with its own .venv, plus web/.web-venv and compiled
web/web/frontend/dist. Build in the final absolute slot path so virtualenv
entrypoints do not refer to a relocated source directory.

After creating an empty slot owned by the dedicated builder, run the reviewed
preparation script as that non-root account from a separate checkout with
read access to the prepared wheelhouse and npm cache:

```sh
# SHA and directory values are owner-reviewed and set before invoking this.
# Do not use a private Git token in the URL or command line.
sudo -u bot-release-test /usr/bin/python3 /path/to/reviewed/tools/prepare_release.py \
  --checkout /path/to/clean/reviewed/checkout \
  --slot "/opt/bot-arbitrage-releases/versions/$sha" --sha "$sha" \
  --wheels /path/to/approved/wheelhouse --cache /path/to/approved/npm-cache
```

When the dedicated builder has exited and no process under that UID can
modify the candidate, inspect files/symlinks, clear group/other writes and
set-id bits on regular files, and seal the tree root-owned (recursive
chown without dereferencing any symlink). Never seal a directory containing
unreviewed binaries or credentials. The test job rejects an incomplete slot,
external link other than the system Python interpreters, writable/non-root
file, secret filename, runtime/web source mismatch, failing dependency
check, failing test or build mismatch. The test runner executes under fixed
systemd isolation; owner must provision and verify the sandbox during F09.

## Backup, activation, rollback

Before running any of these local requests, use the existing independent
Worker controls and cooperative NetSwap Stop; reconcile any Normal open or
unknown actions first. Do not force-kill or discard history. The guard
requires all listed fixed workers/probes, resume, Telegram service/socket,
web dashboard and control socket to be loaded and fully inactive, with no
systemd job; NetSwap running intent must already be stopped. Perform
companion/dashboard shutdown as a planned local maintenance operation, not
through the requester. Do not run during service startup/reboot. Complete
the local request after stopping the units; reopen dashboard intentionally
after verification. Nothing automatically starts any unit, including trading.

F09 installs separate aliases to `/opt/bot-arbitrage-releases/current/bot`
and `/opt/bot-arbitrage-releases/current/web`. Do not replace legacy
installation paths with symlinks yet; that migration requires a verified
backup and F09 acceptance. The switch is atomic for both trees, preserving
old release directories, and first creates a verified private state backup.
No script automatically implements a systemd unit or DB migration.
Review compatibility of current data with a rollback candidate before
confirmation. If a rollback is denied or unverified, do not retry an order
or overwrite journals. A crashed/running or unverified job may be inspected
and reconciled locally with the exact request ID (`maintenance_admin
reconcile ID --confirm ID`); this only records observed metadata, not
re-execution.

## Recovery

Create a private backup from a quiescent managed installation. State,
credentials and selected service config are protected in a root-only vault,
never a downloaded web archive. Verify disk space; backup is bounded, not a
full VPS snapshot and not an encrypted offsite copy. Recovery creates a
verified root-only isolated copy. Inspect original mode/UID/GID metadata
locally; it deliberately does not install permissions/credentials into
live paths. Use F03 for validated configuration recovery and obtain explicit
owner review for any incident restoration of real journals or auth/Telegram
state. Never automatically rewind an execution journal or resume a service
from restored boot flags. Keep the vault and old slots until separate
owner-approved retention/secure offsite procedures are in place.
