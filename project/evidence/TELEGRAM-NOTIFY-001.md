# TELEGRAM-NOTIFY-001 r1 · Delivery to Project Agent 0

**Implementation delivered for review. Merge HOLD pending separate owner acceptance.**

Base main dddca8a7e7de866aea1071541d191db621dd01fe.
[Approved release](../missions/TELEGRAM-NOTIFY-001.md) at 0af932016af507784da7d35e126c3f062cb79d52.
Implementation e56f02660d5516e16346f63c6d26e94f7c5666c1 verified with git ls-remote
on feature/telegram-notifications. The PR and chat handoff identify the evidence commit.
[Owner installation, update, rollback and usage procedure](../../deploy/TELEGRAM.md).

## Scope and changed files relative to release

| Work | Files and purpose |
|---|---|
| W01 | Existing approved mission and release branch retained |
| W02–04, W08–11 | metis_telegram.py, telegram_store.py and notify_events.py provide HTTPS polling, owner checks, durable delivery, counters, queries, event projection and control |
| W05–08 | dex/netswap/service.py, dex/netswap/normal.py, trade_execution.py, paper_trading.py, metis_service.py and logging_utils.py integrate existing observations, outcomes and lifecycle |
| W12 | deploy/metis-telegram.service, deploy/metis-telegram.socket, deploy/telegram.conf and deploy/49-metis-telegram.rules isolate processes and grant only fixed start |
| W13 | tests/test_telegram.py adds 21 offline tests |
| W14–15 | deploy/TELEGRAM.md and project/evidence/TELEGRAM-NOTIFY-001.md provide operator and review handoff |

## Verification

Python 3.12 with repository requirements. First dependency-incomplete run failed imports.
The initial 237-test working tree run then had four failures. An ignored obsolete cache
directory affected the removal assertion. Three exact-cycle assertions exposed extra INFO
lines. Opportunity detection and Dry-Run inventory update detail now use DEBUG.
No original test was edited. Clean tracked snapshots exclude local caches without
deleting them. The 237 existing tests passed and the combined run passed 258/258
with no failures or skips. Socket and socketpair creation were denied by libseccomp.
Reproduce on Linux with dependencies installed using the following commands.

```sh
snapshot=$(mktemp -d)
git archive HEAD | tar -xf - -C "$snapshot"
(cd "$snapshot" && python tools/run_offline_tests.py)
XDG_RUNTIME_DIR=$(mktemp -d) systemd-analyze --user verify deploy/metis-telegram.socket deploy/metis-telegram.service
git diff --check 0af932016af507784da7d35e126c3f062cb79d52 HEAD
git ls-remote origin refs/heads/feature/telegram-notifications
```

Offline unit-file verification passed in user mode. This checks parsing and dependencies
available here. A real system manager, polkit authorization and a Telegram account
remain owner verification steps. No VPS, real Telegram credentials, live exchange,
wallet signing, approvals, transfers, service starts or merges were used for delivery.

## Acceptance matrix

All results below are offline implementation evidence. Owner operational acceptance is open.
Test names refer to tests/test_telegram.py unless otherwise stated.

| TG-AC | Offline result and evidence |
|---|---|
| 01 | Pass. Positive evaluated estimates on both paths, including below threshold. dry_run_real_pipeline and normal_mocked_reconciliation |
| 02 | Pass. Repeated paper assessment reports insufficient funding. dry_run_real_pipeline |
| 03 | Pass. Internal dispatch anchor queues no message. silent_dispatch_anchor_and_transfer |
| 04 | Pass. Terminal outcomes bypass counters. failed_incomplete_and_success_bypass_threshold and existing paired execution cases |
| 05 | Pass. UNKNOWN, terminal Pending and valid resolution, with restart. normal_mocked_reconciliation and unknown_completion_restart |
| 06 | Pass. owner_formula checks both sums and signed differences with nonzero METIS residual |
| 07 | Pass. no_fabricated_profit and silent_dispatch_anchor_and_transfer reject missing, nonfinite and conflicting evidence |
| 08 | Pass. Separate mode keys, labeled paper and Normal projections. owner_configuration_and_health_are_read_only |
| 09 | Pass. independent_consecutive_and_recovery interleaves identities across SQLite reopen |
| 10 | Pass. Same test checks critical failures 21, 42 and 63 |
| 11 | Pass. Same test checks a single Recovery and silent pre-alert reset |
| 12 | Pass. Balance/config observations are silent. Monitor enqueues changes only |
| 13 | Pass. capacity_restart_priority checks 1000 cap, priority and both drops |
| 14 | Pass. outage_and_global_rate_limit and full_local_channel_never_blocks. Trading never waits for Telegram HTTP |
| 15 | Pass. authentication and sender_credentials reject wrong user, room, forwarding and local UID |
| 16 | Pass with mocked systemd. fixed_start_stop_restart, drain_gate and service_control_fail_closed |
| 17 | Pass by unit review. Companion requires only its own socket. No trading service dependency |
| 18 | Pass. Existing execution recovery suite and normal_mocked_reconciliation check submission counts. No journal mutation by Telegram |
| 19 | Pass. menu_logs_and_no_echo, owner_configuration_and_health_are_read_only and persisted trade reports |
| 20 | Pass. Fixed commands and projection only. No configuration writer or shell |
| 21 | Pass offline. safe_log_projection, menu_logs_and_no_echo and transport_no_redirect_or_token_log. Validate host permissions during install |
| 22 | Pass. confirmation_expiry_replay_restart commits consumption before action. drain_gate checks invocation and expiration |
| 23 | Pass. 237 existing plus 21 new tests |
| 24 | Complete. deploy/TELEGRAM.md includes installation, verification, operation and rollback |

## Boundaries for owner review

- Only opportunities actually evaluated by the worker can be reported. No new market reads,
  routes, fees, volumes, thresholds, order policy or execution permissions were added.
- Paper results use the transaction's inventory and simulated execution price. Normal
  uses the first durable action observation, an unchanged inactive stable from a full
  observed frame no older than 60 seconds at dispatch, actual leg deltas including fees
  and gross KuCoin fill VWAP. Every projected asset must reconcile. The inactive asset
  is not freshly queried at dispatch. Available balances cannot detect offsetting
  external movements with zero net effect. Incomplete evidence or a conflicting transfer
  can leave profit Pending indefinitely. New dispatch ends the prior balance matching
  window. No inference from account-wide P&L or later unrelated transfers.
- Persistence starts at SQLite ingestion. The local asynchronous buffer and datagram
  handoff can lose events on process failure or saturation. Drops are logged when
  detected. Delivery after an ambiguous HTTP result may duplicate a stable event ID.
  Structured history excludes raw logs. Counters use mode, operation and route or venue
  where available. Host failures outside the instrumented service require local review.
- A service result verifies process state, not market readiness. A slow or unresolved
  trade may block a requested stop. No forced stop, lock replacement or journal reset.
  Owner verification must include the host-specific unit, credential and polkit checks,
  private-chat Dry-Run trial and explicit separate acceptance before any merge.
