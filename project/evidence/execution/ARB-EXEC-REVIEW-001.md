# ARB-EXEC-REVIEW-001 — Independent Stage 8 review

Review date: 2026-12-08. Repository `elvito2808/Bot-Arbitrage`, `main`. Authorized release `0608c894e8366a2b618da49d1a23e3a72a7be60c`; delivery `26e04f32c12dd49a496248e2af413fab45398d7d`. GitHub confirmed delivery as main head and exactly two fast-forward commits ahead, zero behind, 21 changed paths.

## Verdict: CORRECTION REQUIRED — NO OWNER ACCEPTANCE YET

The 140/140 socket-denied tests (105 prior + 35 new) are **Codex-reported**, not independently rerun here. The review inspected the GitHub delivery evidence, implementation coordinator, journal, resource manager, both DEX adapters, KuCoin adapter/transport, Stage 8 test bodies and relevant runtime integration. Offline architecture and conservative activation gate are substantially present. Nevertheless the following evidence discrepancy prevents unconditional or conditional offline acceptance until corrected or explicitly scoped by the owner.

### BLOCKER B01 — terminal balance observation is not settlement reconciliation

`trade_execution.py:TradeCoordinator._finish` invokes `_observe(resources)`, which verifies only that requested balances exist and are nonnegative, and then unconditionally persists `COMPLETE` / `FIRST_FAILED` / `ABORTED` and releases the trade hold. There is **no check that authoritative post-trade balances reconcile with the durable before-trade baseline and action-by-action net cash/asset deltas**, or that the resulting exposure is fully accounted for. `TradeCoordinator._start` snapshots available balances but does not persist a baseline for subsequent delta validation. The existing `tests/test_trade_execution.py:test_all_directions_dex_first_and_actual_pnl` fixture returns constant balances (100000) before and after simulated trades and still asserts `COMPLETE`. Thus these tests cannot support W09/W11's claimed authoritative cross-venue settlement before releasing protection. Balances can legitimately vary with outside transfers/holds, so the correction must either provide a reliable provenance/attribution protocol or explicitly fail closed where authoritative reconciliation cannot prove disposition; naive equality against an account balance is insufficient.

### REVIEW ACTION R02 — exact action and nonce provenance

`execution_journal.py` persists `(venue, identity)` uniqueness and the NetSwap proof includes nonce, but integrated NetSwap dispatch does not insert a wallet/nonce uniqueness record into the existing NetSwap venue journal. Confirm that no distinct signed hashes can reuse one wallet/nonce across pending or terminal integrated attempts, across restart, or across other writers. Add specific offline cases; if any ambiguity is present block dispatch. This is an outstanding verification request, not proof of an observed duplicate send.

### REVIEW ACTION R03 — actual fee conversion evidence

`dex_execution.py:_dex_actual` values native Hedera/METIS fees using `rate` embedded from reserve-ratio quote observations, not independently demonstrated exact executed USDT proceeds. Distinguish actual on-chain fee units from their estimated stablecoin valuation in reports; require bounded/verified valuation and avoid representing estimated converted costs as exact realized USDT P&L. Keep this activation gate open until independently corroborated.

### REVIEW ACTION R04 — additional negative and crash-window tests

Add tests for post-trade balances inconsistent with signed/canonical receipts and exchange fills; unexpected post-trade deltas; external activity while in flight; terminal receipt with missing attribution; nonce replay despite different signed hash; crash immediately after terminal venue state but before `_finish`; and invariant that unresolved/incomplete results never release holds or report realized P&L. Preserve all 140 previously passing tests and socket denial.

### Confirmed positive implementation characteristics

- DEX-first ordering, common trade identity, durable pre-send intent, frozen policy and distinct retry identities.
- Atomic resource holds and shared exposure filtering, local `flock` ownership, fail-closed legacy journal admission.
- Verified-account KuCoin fee policy gate, HF FOK-only port, terminal fill lookup/pagination.
- Restart never re-sends automatically; unresolved first-leg exposure quarantines affected resources.
- Ordinary `main_bot` CLI provides no operational execution factory; Normal disabled. No live deployment/fee/account evidence.

### Remaining non-code gates

Independently verified Hedera ABI/alias, native/HTS fees and account eligibility; Metis deployed pair, nonce, actual deltas and L1+L2 bounds; KuCoin Classic Spot account fee, permissions and pagination; cross-host ownership; legacy journal disposition; owner-only read-only VPS checks after development; separate explicit owner activation. No live or VPS tests were performed by this review.

## Required next step

Authorize an offline corrective pass under `ARB-EXEC-CORR-001` limited to B01 and R02–R04 without rewriting approved modules or changing decisions 68–85. Do not grant Stage 8 owner acceptance, activate Normal, perform network checks, create real orders or transfer assets. After correction, return verified main SHA, updated evidence and blocked-socket regression results for independent re-review.
