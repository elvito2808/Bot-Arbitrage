# SAUCERSWAP-CORR-001 — Complete the SaucerSwap module from existing baseline

**Repository:** `elvito2808/Bot-Arbitrage`
**Execution branch:** `main`
**Handoff baseline:** `589ecf7b8e07101c89adbba2bb98dcc88cac6ffd`
**Authorizing owner checkpoint:** `99129d63fe56aca7088a71543f989722a8e23201`
**Review:** `project/evidence/saucerswap/SAUCERSWAP-REVIEW-001.md`

## Mission
Continue from the delivered implementation, **do not rewrite from scratch**. Read the full `ROADMAP.md`, the prior evidence, the source files, tests, and review before any edits. Complete all remaining internally implementable SaucerSwap V1 features under the existing owner's comprehensive authorization. No additional routine owner approvals are required. Follow the owner-approved decisions 17–32 and existing project rules.

## Scope
1. Independently validate published contract interfaces, actual ABI and numeric/alias mapping using reputable source records. Distinguish source-level proof from independently confirmed deployed evidence. Preserve fail-closed behavior when deployed verification is unavailable. Never guess.
2. Complete secure native signing/submit/authoritative receipt handling for ED25519 and ECDSA using injectable interfaces and synthetic offline keys. Match key against independent ledger account public key and do not log secrets. `UNKNOWN` must block all subsequent sends until authoritative reconciliation. Do not send live transactions.
3. Complete USDC association and bounded allowance policy (5000 USDC), fee caps (1 HBAR per transaction), slippage 0.01%, 30s deadline and receipt timeout, 10 HBAR reserve, exact 10000 HBAR amounts in either direction and fee-aware buy/sell paths. Ensure full, defensible native/HTS/custom fee coverage; if reliable coverage cannot be obtained, block Normal instead of treating gas as sufficient.
4. Implement needed HBAR Worker 10s scheduler, 5s quote freshness, 300s balance refresh and pre/post balance checks, approved manual RELOAD semantics, Simulation with no signing or state changes, lifecycle authorization boundary, Zilliqa-style per-Worker logs, and a narrow shared opportunity/execution interface. Do not implement KuCoin or unrelated modules.
5. Add extensive strictly offline tests for signing, submission, receipt results/UNKNOWN reconciliation, duplicate guarding, safe retries, config reload, scheduler, abnormal provider data, fee rules, owner diagnostics and integration. Run with socket creation denied. Fix actual internal defects; don't claim runtime verification from fixtures.
6. Keep the owner VPS diagnostic **read-only**, with unambiguous instructions to verify chain, pool EVM alias, deployed code/ABI compatibility, account key, balances, custom fees and quote behavior. Do not ask for any private key for diagnostics. Do not run network tests yourself.
7. Update ROADMAP, README and delivery evidence in GitHub; record actual test commands/results, exact code/dependency SHAs, what is verified vs pending VPS, and a clean final remote readback. Avoid force-push and unrelated branches.

## Hard limits
No live Hedera / SaucerSwap / Mirror Node / KuCoin / WebSocket operational tests by Codex. No signing or broadcasting real transactions; no actual approvals, associations, transfers, or orders. All test keys and chain responses must be synthetic. Public documentation research is allowed. No real Normal enablement or live trading authorization. 403 alone is not evidence of code defect.

## Completion criterion
If source or deployment evidence required for live execution is unavailable, deliver all safe offline-code portions and document a **specific, blocked deployment gate**. Do not label the full production module complete or silently substitute guessed ABI/fees/aliases. Produce a new consolidated evidence report and return one short handoff with head SHA and test counts. Start the correction now.
