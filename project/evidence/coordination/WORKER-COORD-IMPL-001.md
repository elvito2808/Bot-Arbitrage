# WORKER-COORD-IMPL-001 — Stage 7 delivery

Date 2026-12-08. Repository `elvito2808/Bot-Arbitrage`, branch `main`.
Design baseline `2462c1e012f117501f34d44fdbb0bea650933fc5`.
Authorization and regression baseline `b14f40e263374a71059892913cef3ad4dd2ae59d`.
Implementation `29584ae912b1c531d4ea476a2a5379c124bcba65`.

**Handoff to Project Agent 0.** Review this delivery commit on `main` and the implementation commit above against the authorized mission. The tests below were executed by Codex. Independent review is pending.

## Changed paths

- `hbar_simulation.py` and `metis_simulation.py` share the directional evaluation, KuCoin leg and funding report. NetSwap supplies its own chain, deployment, quote and fee validation.
- `dex/netswap/execution.py` exposes the existing per-operation intent/block/L1/L2 fee check for reuse by Simulation.
- `kucoin/client.py` provides one public feed owner and one immutable, single-flight snapshot of account available balances.
- `balance_manager.py` implements process-local atomic holds and a fail-closed startup admission contract for injected journal inspection.
- `main_bot.py` and `workers.py` run independently paced threads, per-worker cycle-boundary RELOAD, worker-specific logs and bounded joins.
- `tests/test_worker_coordination.py` adds 21 synthetic tests. The existing lifecycle regression in `tests/test_arbitrage_simulation.py` uses the new shared client factory and checks the real thread join path.
- `README.md`, `ROADMAP.md` and `project/evidence/coordination/WORKER-COORD-IMPL-001.md` record the owner procedure, status and review evidence.

## Offline verification

From the repository root in the project's Python environment:

```sh
PYTHONPATH=. python tools/run_offline_tests.py
python -m pip check
git diff --check
```

The authorization checkpoint passed **84 of 84 tests** before implementation. The delivery passed **105 of 105 tests**, including the 84 regressions and 21 coordination tests. The runner applies Linux seccomp to deny both `socket` and `socketpair` before test discovery. The coordination suite explicitly asserts EPERM for both. Dependency consistency and whitespace checks passed. RPC, REST and WS paths were tested using fixtures or injected providers. No live connectivity, VPS checks, real signing, orders, approvals, associations, transactions, cancellations or transfers were performed. GitHub source and publication traffic was separate from the test runner.

## Acceptance matrix

| Criterion | Result and evidence |
|---|---|
| AC01 | Pass. All 84 regressions passed at baseline and in the delivered suite. |
| AC02 | Pass. `MetisSimulationTest` checks both directions at 50 METIS, deployment mismatch, missing L1/L2, approval fee inclusion, exact gross/net base fee and conservative FOK bounds. Baseline evaluator tests verify strict threshold equality and separate funding. |
| AC03 | Pass. `test_integrated_cycles_overlap_with_one_account_read` uses a barrier inside concurrent HBAR and METIS DEX quote calls. |
| AC04 | Pass. `test_cli_builds_both_workers_with_one_shared_client_and_feed` verifies the same client and one feed for both symbols. `test_feed_has_one_owner` rejects a concurrent second feed. |
| AC05 | Pass. `test_independent_symbol_freshness_fallback_and_bad_metadata` mixes WS and REST, expires HBAR while METIS remains valid and injects a symbol read failure. |
| AC06 | Pass. `test_single_flight_immutable_available_only_and_no_stale_on_failure` overlaps callers during blocked I/O, checks held-fund exclusion and snapshot immutability, then tests expiry, failure and recovery. |
| AC07 | Pass. `test_concurrent_first_valid_wins_shared_usdt_and_kcs` uses barrier-synchronized requests for the same KuCoin USDT and KCS pools. Each contention round yields one grant. |
| AC08 | Pass. `test_all_or_none_duplicate_keys_floor_and_invalid_evidence` checks late resource failure, duplicate-key aggregation, protected floors and invalid Decimal evidence. |
| AC09 | Pass. `test_concurrent_disjoint_and_sufficiently_funded_resources` grants both requests with separate DEX stablecoins and exactly sufficient shared USDT. |
| AC10 | Pass. `test_foreign_duplicate_release_and_success_invalidates_inflight_refresh` checks replay, foreign ownership, duplicate settlement, rejection of a pre-settlement refresh ticket and a subsequent fresh reduced balance. |
| AC11 | Pass. `test_dispatched_unknown_partial_timeout_and_unreconciled_failure_keep_hold` checks holds after expiry, partial result, timeout and unreconciled failure. A reconciled failure still requires fresh balances. |
| AC12 | Pass. `test_restart_discards_volatile_holds_but_admission_fails_closed` tests fresh manager state and rejects unreadable, incomplete, unresolved and partial journal evidence. |
| AC13 | Pass. `test_healthy_worker_survives_initialization_and_cycle_failures` exercises startup and runtime isolation. |
| AC14 | Pass. `test_stale_quote_and_balance_are_rejected_without_expiring_other_symbol`, independent symbol freshness and reservation expiry tests cover invalidated quote and funding evidence. |
| AC15 | Pass. `test_sighup_is_the_common_manual_trigger_for_independent_files` drives the registered SIGHUP handler, and `test_manual_reload_applies_independently_at_cycle_boundaries` overlaps one running cycle and a peer reload, checking invalid, restart-only and Normal settings. |
| AC16 | Pass. The single-worker CLI regression checks feed join and `test_bounded_shutdown_with_unresponsive_worker` checks the deadline when a read-only task fails to stop. |
| AC17 | Pass. `test_logs_per_worker_and_no_simulated_trade` checks the expected per-worker directories and attribution. Shared feed events use the existing worker loggers. |
| AC18 | Pass. The same logging test and existing HBAR Simulation regression check empty trade logs. |
| AC19 | Pass. `test_normal_controls_rejected_and_runner_denies_sockets` exercises legacy and integrated Worker controls and the standalone KuCoin control. Shipped CLIs expose read-only paths without execution ports. |
| AC20 | Pass. Full 105-test Linux seccomp run and explicit EPERM assertions. |

## Scope and limits

- Simulation can report sufficient funding independently for two workers sharing a balance snapshot. Reservation grants exist only in the injected offline tests. USDC, m.USDT and USDT remain distinct funding resources even when valued at 1:1.
- An expired or canceled undispatched hold releases immediately. A dispatched hold requires verified reconciliation and a fresh balance observation before affected funds can be reserved again. The synthetic manager accepts complete verified balance sets and rejects a read started before settlement. The manager is volatile and process-local. Its journal gate requires complete, resolved evidence for all three journal families. Incomplete evidence blocks admission globally. Existing persistent journals were preserved.
- Stage 8 must supply authoritative cross-venue journal recovery, integrate admission and enforce single process ownership or fail closed. No production execution wiring was added. Normal is disabled and Stage 8 is outside this delivery.
- Remaining evidence includes deployed SaucerSwap ABI and pool alias, full native/HTS and prerequisite costs, deployed NetSwap pair/ABI and enforceable complete L1/L2 costs, actual KuCoin fee currency, rounding, taxes and discounts, canonical receipts and authoritative exchange settlement. The shipped METIS configuration reports partial subtotals without complete fee evidence.

## Owner procedure after all stages

Use the read-only [README procedure](../../../README.md), supply independently verified deployment manifests and public addresses, and use `--integrated` for both workers or `--integrated-hbar` / `--integrated-metis` for one. Private KuCoin balance reads require explicit `--kucoin-balances` and a read-only account key. Use SIGHUP to apply independent control files and SIGTERM or Ctrl-C to stop. Share sanitized outputs with the reviewer. Owner VPS verification remains deferred until the full development sequence is complete.
