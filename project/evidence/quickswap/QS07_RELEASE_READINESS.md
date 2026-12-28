# QS07 — reviewed release readiness and VPS Dry-Run handoff

Date: 2026-12-29 (owner session). **Historical initial local gates PASS; owner subsequently reported a failed VPS core gate.**
See [QS07 gate correction](QS07_GATE_CORRECTION.md) before attempting a new
release; the original candidate must not be reused.
Owner explicitly approved the QS07 correction, PR merge to main, and preparation
of the Dry-Run update. This is not authorization for real trades, credential
changes, Normal, a direct remote deployment by the agent, or deletion of old slots.

## Authority and inputs

- Agent 0, approved QS-REQ-02/QS-PLAN-02, Agent-Management-Framework 2.0.0
  immutable pin 95ea56940489ec864d22cab23ad7149e38e6ad5a (read-only).
- Protected main verified remotely as 7189a5aeaceb1ab08bc3652af2965513378db634.
  Topic parent a2f8e554163f5808325dfc513afb8e3f294fae0e, tree
  87e9f31dafa929f6318dcfd65e788b50857e1fea. Main is the topic's ancestor.
  QS06_OWNER_POLICY.md supersedes external qualification assumptions.
- Prior QS06 advisory independent review and author regression evidence are
  retained. Agent 0 performed the bounded release wording correction, reviewed
  existing installer/switch safeguards and reran the full offline gates.
  No independent live acceptance, no external production provider claims.
- Owner-supplied status: actual current pointer and catalog active both
  e5ef9d895607b5c85e2aaff6bb13734f021d535c; previous
  b8617b8eb630084e3888a71baf66b2894f7f028a; both runtime aliases intact;
  no pending/running maintenance; 9.4 GB available on 19 GB disk. Unit labels
  were partly garbled, so exact idle and service checks remain mandatory.
  No existing VPS state changed; see DEPLOYMENT_STATUS.md.

## Corrections and verification

- Replace stale references to hypothetical paper POL valuation and external
  qualification in user-visible configuration and CLI text. Preserve the
  fixed 0.004471 USDT cost, 0.1% quote-denominated exchange fee, original
  exact volume, DEX-first/finality policy and native reserve/cap checks.
- Clarify that local owner approval must bind the changed shared plan before
  initial Dry-Run start and after settings revisions, rather than relying
  on a stale approval marker.
- Existing systemd unit definitions, MFA, SSL, firewall, trial credential
  isolation and release update script remain unchanged by this correction.
  Do not reinstall systemd or remove the hard Dry-Run drop-in.

| Gate | Result |
| --- | --- |
| Core isolated offline runner | 515/515 PASS |
| Web isolated offline runner | 44/44 PASS |
| Python dependency checks (both environments) | PASS |
| TypeScript/Vite production frontend build | PASS |
| Shell syntax of update, status and trial installer | PASS |
| Git whitespace validation | PASS |

559 tests total; no production signing, order creation, private account reads,
or systemd actions in this checkout. Only synthetic/offline verification.
The owner-approved settings are not automatically written to server profiles.

## Release and trial gate

1. Publish correction to topic by non-forced exact-parent operation, review PR
   into unchanged main, merge through GitHub, independently fetch the exact
   resulting main SHA and check the merge tree equals the tested topic tree.
   No exact new commit is asserted by this prepublication document.
2. Owner uses existing /root/Bot-Arbitrage-web-trial checkout and the
   exact reviewed main SHA provided after readback. Use deploy/update-main.sh
   (no installer rerun). It requires trial mode, clean tree, idle/consistent
   catalog, disk capacity and existing security guards, prepares a sealed
   immutable release slot and runs server-side offline gates.
   Keep every existing slot and the private vault.
3. Before typing ACTIVATE at the explicit terminal prompt, existing panel
   Workers must all be safely stopped and boot disabled. Script rechecks
   inactive services and probes; it verifies a private backup under idle
   locks before atomic switch, then private TLS health and no-cookie 401.
   It does not activate workers. Never force stop, delete failed slots, or
   repeat an uncertain activation. Return sanitized status output.
4. Sign in with existing password/TOTP at https://bot.elvito.site.
   In stopped configuration verify fixed QuickSwap pair/volume, select Enabled,
   set 0.2 USDT minimum net profit, 0.5 POL maximum transaction fee and 5 POL
   protected reserve. Leave safe existing route/timing defaults unless
   owner changes them. Enable NetSwap's desired routes; General: shared
   service Enabled and shared KuCoin validity 15 s. Both route switches
   are independent; only shared group lifecycle is coordinated.
   Use primary Polygon RPC for the initial trial unless backup permissions
   have been separately verified.
5. Owner CLI (sudo metis-bot): verify 1 Select Mode > 1 Dry-Run (or already
   Dry-Run); 12 Shared QuickSwap settings > 3 Paper allocation. Enter explicit
   hypothetical ORBS/USDC.e/POL and KuCoin ORBS amounts; no deposit or
   account secrets. Preserve existing NetSwap/KuCoin paper balances and
   history. Return to parent menu and choose 2 Start locally. Do not select
   Normal, local Normal credentials, or initialize a live Polygon journal
   for this trial. Existing Telegram companion profile remains.
6. Owner may disconnect SSH after verified startup; keep boot disabled at
   the end of trial. Observe both worker rows, live DEX/CEX buy and sell,
   shared cache freshness/default 15 s, independent opportunity cycles and
   source/invocation/revision status, paper balance updates, Trade History
   mode Dry-Run and ORBS/USDC.e filter, plus notification/health status.
   No paper fill or profit is guaranteed. Stale prices skip rather than wait.
   Verify Safe Stop on either group row stops both trading routes; MMFinance
   and Ubeswap remain separate and read-only. Do not enable boot unless the
   reboot test is explicitly approved. No forced stops.
7. Actual VPS login, worker observations and lifecycle acceptance remain
   pending. Record owner-supplied sanitized output. New shared paper ledger
   can block a code-only rollback to incompatible F11 even though its slot
   and backup remain; use separately reviewed, verified backup/restore and
   journal continuity, not deleting or resetting history.

Normal credentials, native wallet funding/allowance and final operational
permission checks, and any real order activation are deferred to the separately
approved final phase. Keep the hard trial guard and credential isolation intact.
