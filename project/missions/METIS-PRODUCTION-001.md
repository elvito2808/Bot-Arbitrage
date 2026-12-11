# METIS-PRODUCTION-001
Owner authorized integrated development and offline testing. Agent 0 coordinates; Codex implements. Repository elvito2808/Bot-Arbitrage. Target main via protected pull request, never bypass rules. Inspect current baseline, roadmap and prior evidence; preserve existing safety policies except explicit changes below.

## Binding decisions 1–23
1. Independent of CLI/SSH.
2. Auto-start on server boot.
3. Unlimited connection retries, configurable default 5s.
4. Disconnect blocks new trades; reconnect indefinitely, preserve prior operations.
5. Insufficient allowance blocks only affected direction; log and continue.
6. Reject expired quote before first submission.
7. Second leg uses original valid quote, otherwise fresh quote, within existing risk limits.
8. Dry-Run initial hypothetical balances from config.
9. Historical profit since first run.
10. Persist CLI config edits, apply at safe cycle boundary; infrastructure changes require restart.
11. Mode change only after stop and prior operations resolved.
12. Insufficient funds log and continue.
13. Exclusive account use unknown.
14. Boot restores saved mode after reconciliation, subject to separate production authorization and safety gates.
15. First valid request wins atomic reservation.
16. Refresh balances at startup, after trades and independent configurable timer.
17. Dry-Run restart resets hypothetical balances from config, retains historical P&L.
18. Historical net profit/loss after costs; unresolved trades separately reported.
19. Stop blocks new trades, resolves current trade under existing policy, persists unresolved state if necessary.
20. Exact configured volume from first cycle; never auto-reduce.
21. Independent balance refresh default 30s configurable.
22. Investigate/log external balance changes; accept nonconflicting changes, block affected trades on conflict until resolved.
23. No per-stage approval needed for development/offline tests. VPS and real activation separately authorized.

## Additional requirements
- METIS only active; retain HBAR code disabled, no HBAR connections/trades. KuCoin always shared across workers. Shared DEX wallet resources coordinated too where applicable. Key reservations by actual account/network/asset; reserve full funds and fees atomically before first leg, revalidate, release only after attributed settlement. Preserve unresolved holds across restart. External spending cannot be prevented by local reservations; fail closed on conflict.
- Never automatically transfer assets or approve tokens. No live signing, orders, transactions, approvals, transfers or VPS operations in this mission.
- Startup: validate config, connect Metis and KuCoin successfully before proceeding, load balances into memory, check allowances, then cycle. Fetch DEX then KuCoin quotes for exact configured volume, calculate final prices including costs, cache immutable snapshot for 10 seconds (monotonic age, both sources fresh). Use same valid quote subject to slippage/fee/risk guards. Refresh balances after arbitrage. Wait configurable 5s from end of cycle to next start. Retry waits interruptible.
- Normal real execution path; Dry-Run uses real market data but simulated submissions, never live write/signing paths; simulated inventory within session and separate historical ledger.
- Preserve DEX-first, bounded KuCoin FOK, prior max-loss and second-leg retry policy (previous defaults 0.15 USDT and up to 3 retries; verify governing config). Timeout not proof of failure; reconcile before retry, no duplicate sends. Preserve nonce, fee, settlement and risk guards.
- Complete NetSwap and KuCoin production providers, deployed ABI/contract verification, enforceable L1/L2 fee bounds, account fee policy and canonical receipt/fill/ledger attribution. Unknown costs/settlement never zero/success. If external evidence unavailable implement fail-closed gates and report exact remaining evidence; do not claim production ready.
- Numeric CLI main menu: start/stop/restart bot, status, manage METIS/HBAR, exit without stopping service. Worker menu: start/stop/restart/status, config, Normal/Dry-Run, live console log, arbitrage log, error log, historical net profit. Proposed systemd deployment on Ubuntu with single-instance ownership, boot startup, graceful shutdown, persistent state and least privilege. No VPS installation. Protect credentials.
- Three worker log files/streams: console, arbitrage, errors. Preserve existing naming where practical. Include trade IDs, outcomes, costs and errors; distinguish actual and hypothetical P&L.

## Integrated sequence
Config/connections; NetSwap; KuCoin; balance/reservation; arbitrage/execution; logging/profit; lifecycle/CLI/systemd; integration/offline tests. VPS verification and production activation remain HOLD.

## Acceptance and delivery
Inspect existing tests, record baseline SHA and run baseline. Retain regressions and add tests covering all decisions, disabled HBAR, exact volume, reconnect, stop/restart, quote expiry, second-leg refresh, insufficient funds/allowance, concurrent reservations, external changes, unknown outcomes, duplicate protection, durable recovery, dry-run isolation/reset, historical P&L, CLI and boot mode gating. Full suite with socket creation blocked and synthetic credentials only. Report actual commands/counts/failures; no live checks. Static and mocked service/control tests as applicable.
Use clean worktree, non-force push, inspect remote changes; never overwrite concurrent work. Use required PR workflow for main. Do not merge failing or unverified implementation. Update ROADMAP.md and create project/evidence/METIS-PRODUCTION-001.md with baseline, implementation SHAs, criterion-by-criterion evidence, changed files, tests, remaining production gates, exact owner VPS read-only/Dry-Run procedure and rollback/recovery. Keep actual Normal activation disabled pending separate owner authorization and evidence. Verify remote SHA and clean worktree; report PR/merge status accurately. Return concise handoff to Agent 0 with evidence link and checkpoint. No VPS or real activation.
