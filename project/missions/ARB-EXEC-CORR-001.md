# ARB-EXEC-CORR-001 — Authorized offline Stage 8 correction
Owner decision 86 A, 2026-12-08. Repository elvito2808/Bot-Arbitrage, main only.
Baseline: 909ea34a028b82f32d2dd03418929202ac3a1be5.
Read project/evidence/execution/ARB-EXEC-REVIEW-001.md, project/evidence/execution/ARB-EXEC-IMPL-001.md, project/missions/ARB-EXEC-IMPL-001.md and ROADMAP.md. Preserve decisions 1–86 and all previous open gates. Stage 8 acceptance remains pending.

## W01 — Baseline
Verify release head, inspect relevant source and test bodies, run all 140 existing tests using tools/run_offline_tests.py with socket and socketpair denied. Preserve existing assertions and coverage; if an existing fixture encodes the defective behavior, explicitly document and correct its assumptions without weakening the intended invariant. Report baseline and final results separately.

## W02 — B01 authoritative settlement
Persist pre-dispatch authoritative resource observations and attribution context, linked to trade identity, all prerequisites and both legs. Reconcile canonical receipts, complete exchange fills, actual principal and fees, and authoritative post-trade observations before terminal disposition or release. Account for concurrent trades, external activity, holds, credits, fee assets and protected balances; naive balance equality is insufficient. Use durable evidence and explicit attribution or fail closed if attribution is unavailable, contradictory or stale. Preserve unresolved exposure and quarantine affected resources, including after restart. No new reservation database; use existing journal storage with safe schema evolution. No realized P&L for incomplete trades. Do not treat a nonnegative fresh balance alone as proof. Ensure release and durable terminal transitions are crash-safe, and no stale observation can be reused. Distinguish failed first leg and no-send abort from completed two-leg settlement. Preserve independent nonconflicting worker operation.

## W03 — R02 nonce provenance
Inspect integrated and legacy NetSwap writers. Enforce durable wallet/chain/nonce identity and signed-intent provenance across integrated attempts, restart and cooperating writers; different hashes must not bypass nonce protection. Do not blindly resend or replace uncertain transactions. Permit legitimate next nonce only with authoritative evidence; block ambiguous ownership or provenance. Keep existing host and cross-host ownership limitations explicit. No new reservation database.

## W04 — R03 fee valuation
Record actual fee asset and units separately from stablecoin valuation, source, timestamp and evidence quality. Reserve-ratio conversion alone is estimated, not exact realized USDT profit. Distinguish actual cash movements, actual native fees and estimated or independently evidenced conversions; do not double count. Preserve strict entry threshold, frozen per-worker loss cap 0.15 USDT default, bounded completion and retry policy. Unknown valuation or missing bounds must not authorize dispatch or claim exact realized profit. Keep deployment/account/fee gates closed absent evidence.

## W05 — R04 regression and negative tests
Add socket-denied synthetic tests for all four directions, inconsistent/missing post-trade observations, external activity, concurrent shared assets, missing attribution, failed prerequisites and first legs, fee assets, nonce reuse with distinct hashes, restart and crashes at durable intent/send/receipt/settlement/release boundaries, stale snapshots, unresolved holds, incomplete P&L, valuation quality and Normal denial. Preserve all prior 140 regression scenarios. No test may rely on live endpoints or actual credentials. Demonstrate positive settlement with realistic attributed balance changes rather than constant balances alone.

## W06 — Delivery
Update README Persian owner guidance and ROADMAP as necessary; write project/evidence/execution/ARB-EXEC-CORR-001.md with criterion-by-criterion B01/R02/R03/R04 and W01–W06 evidence, test commands/counts, changed paths, limitations, baseline and implementation SHAs. Do not claim exhaustive or production verification. Publish non-force to main only, verify remote head and clean worktree. Return concise handoff for independent Project Agent 0 review and subsequent owner acceptance.

## Absolute restrictions
Offline internal tests only, socket creation denied; synthetic providers and keys only. No live RPC/WS/REST, VPS tests, real signing, orders, approvals, transactions or transfers. Normal remains disabled; no activation, no fabricated evidence, no secrets. Owner alone performs deferred read-only VPS checks after development. Preserve prior deployment, fee, settlement, account, ownership and legacy-history gates. No new branches, no force push, no unrelated rewrite. Do not start another stage. If a requirement cannot be established, report it and fail closed.
