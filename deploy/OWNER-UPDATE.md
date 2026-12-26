# Owner update and Agent handoff (F11 onward)

The owner is not required to know Git, branches, or the active release SHA.
The AI agent reads AGENTS.md and DEPLOYMENT_STATUS.md and obtains current
GitHub main and diff before each task. The release manager verifies the
actual server pointer and catalog; the agent supplies exact reviewed values.
No unattended update is authorized. A public URL being present does not
prove the runtime SHA.

## Routine update (existing F08/F10 Ubuntu VPS)
1. Agent develops from main, tests, reviews, merges and verifies the exact
   resulting main commit. No changes to the server merely by pushing code.
2. Give the owner ONE ready-to-paste block using the exact reviewed SHA;
   do not ask them to determine the SHA. This uses the existing checkout
   `/root/Bot-Arbitrage-web-trial`. Never clone again or pull into /opt.
   Example (AI replaces REVIEWED_FULL_SHA with the actual verified hash):
   ```bash
   (
   set -e
   cd /root/Bot-Arbitrage-web-trial
   git fetch origin main:refs/remotes/origin/main
   git checkout --detach REVIEWED_FULL_SHA
   sudo bash deploy/update-main.sh REVIEWED_FULL_SHA
   )
   ```
   The script refuses stale main, dirty checkout, wrong origin, wrong layout,
   unsafe trial mode, pending maintenance, mismatched live/catalog state,
   insufficient disk, missing security guards, and occupied candidate slot.
   It builds the candidate via temporary unprivileged bundle (removed on
   exit), seals it, executes the existing offline systemd gate, waits for
   explicit owner ACTIVATE and safe stopped Workers, backs up state and
   switches the two runtime aliases atomically. It retains MFA, TLS,
   Telegram configuration and F10 proxy/firewall; it does not start Workers
   or re-enroll MFA. This is not a legacy in-place upgrade.
3. Before ACTIVATE use Workers → Safe Stop and Disable on boot. If the
   gate fails, send the last relevant output without secrets. Do not retry
   or delete failed slots blindly. The current version remains unchanged
   before switch; after an ambiguous switch inspect status instead.
4. Verify valid HTTPS, no-cookie API 401, owner login and all four Workers
   (only read-only or Dry-Run); record the actual status output, not merely
   candidate SHA. Existing manual certificate renewal remains necessary.
5. The agent updates DEPLOYMENT_STATUS.md based on observed result. A doc-only
   commit advancing main does not require redeploying unchanged runtime.
   Preserve previous code slot until replacement accepted.

## Read-only handoff / unexpected state

If there is no authorized VPS connector, present one copy/paste command:
```bash
cd /root/Bot-Arbitrage-web-trial && sudo bash deploy/status.sh
```
It reports actual current symlink, catalog, fixed service states and disk
usage only. Never print secrets, private config, full logs, account addresses
or keys. If script missing, use the same persistent checkout to fetch the
reviewed main (do not change installed release). Interpret the result for
the owner. If unavailable, keep last known state labelled stale/unknown.
Do not ask the owner to identify the installed commit, choose branches
or manually edit service settings.

## Retention and consolidation

Source lives in one persistent checkout; temporary candidate build is not
another permanent clone. The runtime has separate immutable slots under
`/opt/bot-arbitrage-releases/versions`. Keep active plus one last verified
previous slot; keep candidate while testing. Only AFTER acceptance and an
observed inventory, review owner-local exact SHA cleanup under the installed
idle/maintenance locks. Never delete current/previous/candidate or private
vault, live state, certificates, credentials, config, Xray or unrelated
files. Never use wildcard rm or automatic age-based cleanup. Older legacy
source/installation directories require separate evidence of no references
and a verified backup before removal. Until then retain them. This runbook
does not automatically prune files or assume old slots can be deleted.

## Branch transition

F11 switches all future preparation and upstream checks to main. The single
known F08 legacy slot b8617b8 is accepted solely for a pinned code rollback.
Do not delete feature/web-admin-dashboard until the new main runtime has been
verified: the installed F08 release queries that branch, and rollback to it
will require the main transition tool again. Existing draft stacked PRs and
fully merged old refs may be cleaned up once their commit ancestry and any
references have been audited. Never discard changes, rewrite history or
delete unmerged work.
