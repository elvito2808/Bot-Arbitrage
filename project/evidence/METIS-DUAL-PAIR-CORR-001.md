# METIS-DUAL-PAIR-CORR-001 delivery to Project Agent 0

The METIS Dry-Run service evaluates both NetSwap pairs against one KuCoin METIS-USDT book. Each pair has independent enablement, exact volume, profit threshold, stable inventory and allowance. Both share wallet METIS and KuCoin funds. The offline implementation commit is `0a7b47a7965db5f6216f158d10403e086afa71fc`. This delivery is for protected PR #13 and independent review. VPS verification, final owner approval and Normal activation remain on hold. [Owner instruction](../missions/METIS-DUAL-PAIR-CORR-001.md)

## Provenance and disposition

The production baseline was `12bc0c97157d439e3bd3df2f4d9abd7b0c034b1c`. Both histories descend from `6d1beccb1365ddb5352aa3fbbf7dd2fa9f361aec`. The reference was inspected as Git objects using `git log --reverse --stat 6d1becc..5a1555ac` and the file diffs. The existing production branch history was retained.

| Reference commit and file | Disposition in this delivery |
| --- | --- |
| 2da217b · ROADMAP.md | Preserved the two routes, exact initial size of 50 METIS and threshold of 0.15 USDT per route. The current service roadmap records the integrated checkpoint. |
| b2beea9 · docs/metis-dual-pair-simulation.md | Adapted the execution brief into the registered mission, service example and current operator procedure. Reference pre-gas admission and 10/5/300 s pacing/TTL/refresh are superseded by the explicit post-gas instruction and current 5/10/30 s decisions. |
| 1165392 · docs/checkpoints/CP-METIS-DUAL-PAIR-001.md | Preserved as a historical design checkpoint in the reference. This evidence records the implementation against the production baseline. [Original checkpoint](https://github.com/elvito2808/Bot-Arbitrage/blob/1165392830ec075df6f48ee522c1b08cddfb50d5/docs/checkpoints/CP-METIS-DUAL-PAIR-001.md) |
| 5a1555a · README.md | Adapted configuration, route attribution, limits and balance migration for the systemd service. |
| 5a1555a · ROADMAP.md | Adapted the reference result into the current roadmap and evaluation below. |
| 5a1555a · arbitrage.py | Preserved m.USDC as an eligible simulation stable asset. |
| 5a1555a · dex/netswap/client.py | Adapted the pool-only reader to canonical-block reserves, current Factory fee and exact Router cross-checks for both buy and sell. Both routes use the same pricing logic and route-bound intents. |
| 5a1555a · dex/netswap/config.py | Preserved reference token and pool addresses. Added optional paired deployment pins. |
| 5a1555a · docs/metis-dual-pair-simulation.md | Preserved the bridge-list, CREATE2 and Factory findings below. Deployment-specific claims remain blocked pending independent evidence. |
| 5a1555a · examples/paper-balances.json | Preserved independent m.USDC paper inventory. |
| 5a1555a · hbar_simulation.py | Adapted candidate selection and paper recording in the active METIS service. Existing HBAR implementation stays inactive. |
| 5a1555a · main_bot.py | Adapted worker selection to the production service entry point. The legacy Simulation launcher is retained for compatibility. The systemd unit constructs one MissionWorker. |
| 5a1555a · metis_simulation.py | Adapted four directions, exact unequal sizes, shared depth, route-local failures and profit ordering into metis_service.py. Existing market-leg pricing is reused. |
| 5a1555a · paper_trading.py | Preserved route identities, transactional inventory, migration and historical P&L. Mission calls suppress shortfall reset throughout the session, including before the first fill. |
| 5a1555a · tests/test_final_integration.py | Adapted the failed-secondary/healthy-primary scenario to the service with synthetic contract metadata and transport faults. Existing integration tests retained. |
| 5a1555a · tests/test_worker_coordination.py | Adapted the shared worker/client expectation to one service worker, one book call and exact per-size calculations. Legacy coordination tests retained. |
| 5a1555a · tests/test_metis_dual_pair.py | Adapted the five reference scenarios covering pool math and order, profit priority, independent assets/two-fill cap, threshold/expiry/local failure and per-pair config/balance refresh. Current timer tests assert the approved 30 s default. |

## Contract evidence and gates

The pinned Metis bridge list identifies m.USDC as `0xea32a96608495e54156ae48931a7c20f0dcc1a21` and m.USDT as `0xbb06dca3ae6887fabf931640f67cab3e3a16f4dc`. The Router source supplies the pair init-code hash and its exact-in and exact-out formulas. With the reference Factory, native token and sorted token addresses, the offline CREATE2 test derives m.USDC pair `0x5ae3ee7fbb3cb28c17e7adc3a6ae605ae2465091` and m.USDT pair `0x3d60afecf67e6ba950b499137a72478b2ca7c5a1`. The Factory source initializes feeRate to 3 per 1000 and allows changes. Runtime assessment reads the fee. Tests cover rates 3 and 5. [Bridge list](https://github.com/MetisProtocol/metis-bridge-resources/blob/98a1bba0589f9b64cca1a82fd9804aeba793ee92/metis-l2-token-list.json) · [Router](https://github.com/Netswap/exchange-contracts/blob/5422a4deb405b42827120702999bd41f029d6f6b/contracts/NetSwapRouter.sol) · [Factory](https://github.com/Netswap/exchange-contracts/blob/5422a4deb405b42827120702999bd41f029d6f6b/contracts/NetswapFactory.sol)

Simulation checks chain ID, bytecode presence, Router/Factory/pair relationships, token order, 18/6 decimals, fee rate, reserves, exact Router totals, canonical block identity, expiry, wallet balances, allowances and nonce. Pinning mode requires the appropriate runtime hashes for each route. Unknown costs, missing account-fee evidence and ambiguous settlement block admission. Historical runtime pins, proxy status, actual account policy, enforceable Metis L1 fee ceiling and complete canonical receipt/fill/ledger attribution still require external evidence. The m.USDC execution planner is gated before signing. Neither route is authorized for Normal.

## Accounting and controls

Logs give the direction, volume, gross buy/sell totals and spread, pool fee including integer rounding, price impact against the reserve ratio, KuCoin fee, estimated gas, pre-gas and post-gas profit. Embedded pool costs already affect the Router totals. Admission requires estimated **post-gas** profit strictly above the route threshold. Stable assets are valued at 1:1 for hypothetical reporting. Actual realized profit requires independently attributed settlement.

The service obtains DEX quotes first, then a single immutable book. Each distinct configured amount is priced against that book. Candidates compete in descending estimated-profit order. SQLite's immediate transaction checks balances and commits the two hypothetical legs, observation identity and inventory together. A stop, stale quote, changed book, duplicate observation or insufficient funds prevents a new fill. A successful fill consumes that pair's slot and triggers fresh balance, allowance, nonce, fee, funding and freshness checks before another pair can fill. Each cycle admits at most two fills. The existing real execution journal retains unresolved holds until attributed settlement.

## Offline verification

The recovered worktree contained the uncommitted implementation, a 192/192 baseline pass and a 199/199 development pass. The local and remote heads still matched the authorized baseline. The work continued on top of that tree. Final implementation testing passed **202/202**, comprising all 192 baseline scenarios and ten dual-pair tests. There were zero failures or errors in the 4.813 s implementation run. Initial scoped Pyflakes checking identified two unused test imports. The final static check passed after cleanup. These are Codex results. Project Agent 0's independent acceptance is pending.

```sh
env -i HOME=/workspace/work PATH=../venv/bin:/usr/bin PYTHONPATH=. ../venv/bin/python tools/run_offline_tests.py
../venv/bin/python -m compileall -q .
../venv/bin/pip check
../corr-lint/bin/pyflakes arbitrage.py dex/netswap/{client,config,execution}.py dex/saucerswap/rpc.py kucoin/client.py metis_cli.py metis_service.py paper_trading.py tests/{test_metis_service,test_metis_dual_pair}.py
git diff --check 12bc0c97157d439e3bd3df2f4d9abd7b0c034b1c HEAD
```

The suite installs Linux seccomp denial for socket and socketpair before test discovery. Fixtures provide synthetic keys, balances, RPC replies, order books and journal state. No venue or VPS tests were run.

## Owner migration and future VPS procedure

Keep the existing VPS service stopped pending owner authorization. The existing read-only setup, permissions, prior-journal manifest, backup, rollback and recovery procedure applies. [Baseline owner procedure](METIS-PRODUCTION-001.md#owner-only-vps-procedure-after-separate-authorization)

1. After approval, back up stopped state, journals, config and the reviewed release. Check the installed revision against the reviewed PR checkpoint. Preserve every unresolved journal and require reconciliation before restart.
2. Keep `mode` set to `Dry-Run`. Use the top-level `enabled`, `amount` and `profit_threshold` for m.USDT. Add `"usdc": {"enabled": true, "amount": "50", "profit_threshold": "0.15"}` for the second route. An omitted `usdc` keeps a legacy service single-pair. A balance timer change requires restart. [Service example](../../examples/metis-service.json)
3. Add a separate decimal-string `m.USDC` balance under `NetSwap` in balances.json. Keep existing wallet METIS, m.USDT and KuCoin balances. Zero is a valid starting inventory. An existing paper ledger retains historical trades. A service restart reloads hypothetical inventory from configuration after the existing startup gates. [Balance example](../../examples/paper-balances.json)
4. Use only a General/read-only KuCoin key, public wallet address and reviewed fee evidence. If deployment pinning is configured, supply independently verified `usdc_pair_hash` and `usdc_token_hash` in addition to the original pins. Missing secondary pins block that route. Never fill these fields from test fixtures.
5. In a separately authorized read-only session, follow the baseline unit procedure. Inspect logs/METIS/arbitrage_bot.log for all four directions, the common book and exact sizes, gas and threshold outcomes. Inspect trades.log and CLI menu 5 → 10 for route attribution. Set unequal sizes using menu 5 → 5 and check the next safe cycle. Validate expiry, isolated route failure, shared connection loss, stop/drain and restart history. Report unknown observations and redact account data. Production activation and merge require separate owner decisions.

### Concurrent journal inspection correction

A subsequent 202-test checkpoint run had one failure in `test_parallel_disjoint_workers_can_both_reserve_and_send`. One disjoint synthetic worker returned UNKNOWN while its peer returned PENDING. Inspection found separate reads of the NetSwap nonce claim and its linked KuCoin-journal action. A concurrent commit could fall between them. The first attempted snapshot fix produced one timeout in 60 repetitions. Correction `fe337a870240f3108112e28fab84d5019c0267bc` uses one attached-database read transaction and acquires the databases in writer order. The existing assertion and its deadline were preserved. All 150 repetitions then passed under socket denial, followed by 202/202 full-suite passes in 4.999 s. The compile, dependency, Pyflakes (including execution_journal.py) and diff checks passed.
