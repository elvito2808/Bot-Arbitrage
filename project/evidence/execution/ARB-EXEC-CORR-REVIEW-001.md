# ARB-EXEC-CORR-REVIEW-001 — Independent Project Agent 0 review

Date: 2026-12-08. Repository `elvito2808/Bot-Arbitrage`, `main`.
Authorized corrective release `bcfbc5ce58f7cb2405c32ab35c7af2fff0340af3`.
Reported implementation `a20f8ddc88b2f45620c209bd98141e0faba223f2`.
Verified delivery/main head `7d7009e5d165f535598a1f1e8680e7bff9b56627`.
GitHub compare: two commits ahead, zero behind, 14 changed paths.

## Verdict: RECOMMEND CONDITIONAL OFFLINE ACCEPTANCE, SUBJECT TO OWNER DECISION 87

The corrective code directly addresses the four Stage 8 independent findings under owner decision 86 A. This is a source inspection and evidence audit, **not** independent execution of tests, provider integration verification, production acceptance, or authority to activate Normal. Codex reports all 153 socket-denied tests passing (140 baseline cases and 13 added); this review did not rerun them. No independent worktree-cleanliness verification is available from GitHub metadata; Codex reports a clean working tree.

### B01: addressed for the injected, independently verified settlement contract

`settlement.py` validates full canonical cursor windows; source consistency; opening, pre-dispatch and final available/held positions; action-specific net asset movements and fee debits; unrelated movements; protected floors; and zero outstanding holds attributable to completed actions. `ExecutionJournal` persists baseline, pre-send observations, action results and disposition; `TradeCoordinator._finish` now requires a reconciled attributed window before terminal disposition, invalidates local balance observations and settles holds. Corrupt, missing, stale, incomplete or contradictory evidence fails closed. Synthetic tests cover changing balances, missing attribution, external activity, shared USDT, held balances, crash after durable terminal disposition and restart. **Caveat:** the production-grade source capable of supplying authoritative complete cursors and attribution is neither included nor verified. Read-only balances alone do not satisfy the contract. A provider's unverified `authoritative=True` declaration is not independent proof. This gate remains closed for Normal.

### R02: addressed within the declared shared on-disk namespace

Integrated NetSwap uses the same wallet/chain nonce reservation journal as the standalone writer, with intent hash, canonical signed hash and pinned nonce evidence. The cross-database transaction uses SQLite attached rollback journal synchronization to link nonce claim and cross-venue intent, with fail-closed mode requirements. Tests cover duplicate nonce with different hashes, unresolved and terminal nonce reuse, next nonce and rollback. **Caveat:** guarantees do not cross independent journal filesystems, external writers or hosts; verified nonce source and exclusive wallet ownership are activation gates.

### R03: addressed with deliberate limits on reporting

`FeeValue` records fee asset, independent source, expiry, bounded versus exact quality, maximum valuation rate and optional exact rate. DEX actual fee units and their economic bound are kept separate; `Actual.realized` returns no exact profit if nonzero costs have only bounded conversion. `_finish` records bounded P&L separately from exact realized P&L. KuCoin KCS valuation is separately accounted. **Caveat:** exact native fee valuation, actual HTS policy and account fee observations are not supplied by the real deployment; bounded loss remains a model criterion, not a real-world guarantee.

### R04: synthetic negative coverage exists

New test bodies cover fresh-but-inconsistent positions; unattributed movements persisting across restart; external activity; stale/incomplete source windows; held balances; missing failed-prerequisite proof; nonce conflict/rollback; exact-versus-bounded profits; shared-account overlaps; and terminal-disposition crash windows. The original suite remains reported as 140 passing. No independent test rerun was performed.

## Conditional acceptance scope

Accept only the Stage 8 **offline, guarded implementation and synthetic evidence**. Do not infer verified deployment, network behavior, canonical account movements, actual fees, live order execution, realizable profit, or VPS readiness. Do not mark any prior operational evidence closed. The read-only CLI does not construct the write providers or an activated execution session; Normal remains disabled. Continue to quarantine unlinked legacy journals, unresolved exposure and inconclusive reconciliation. Host-local lock is not cross-host ownership. No live RPC, WebSocket, REST, VPS, actual signing, orders, approvals, transactions or transfers were conducted in this review.

## Recommendation and next step

Request owner decision 87: **A** approve conditional offline Stage 8 acceptance preserving all above restrictions, record an acceptance checkpoint in GitHub, and stop without starting another development stage; or **B** hold acceptance for additional offline corrections. No owner acceptance checkpoint is created by this review.
