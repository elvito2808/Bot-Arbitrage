# METIS-OWNER-SIMPLIFY-001 | PR 13

[Owner override](https://github.com/elvito2808/Bot-Arbitrage/pull/13#issuecomment-7635991008) · [Mission record](../missions/METIS-OWNER-SIMPLIFY-001.md)

Baseline 673cfae83b1aed04f764e658f43afef695f8727f. Implementation 6103f2981226c58a39fe7ccf59940dc8592a4f39. The PR handoff identifies the inclusive delivery commit. This supersedes conflicting METIS instructions in prior records. Normal remains inactive. No live or VPS tests, real signing, orders, approvals, transfers, merge or main changes.

## Costs and inventory

Both routes use exact Router inputs/outputs cross-checked against reserves, Factory fee and token order. Keep the Router amount including price impact and pool rounding. For stable amount G and Factory rate f per thousand, incremental owner cost = G × max(0, 3 − f) / 1000. At G = 100 and f = 2, debit 0.10 additional stable units. At f = 3 debit nothing extra. If the Router already charges more, never credit a fictional rebate. This models the 0.3% aggregate as a rate, without adding gas or charging the embedded pool fee twice.

KuCoin buy and sell cost = gross depth notional × 0.001 USDT rounded up to the quote increment. Paper net = gross sell − gross buy − KuCoin fee − incremental owner cost. Paper debits each cost once in the relevant stable asset and uses 1:1 stable parity. Normal compares conservative slippage limits using the same cost policy. Transaction gas units and gas price remain necessary for signing and native funding. No historical gas samples, L1 guarantee, account-rate lookup, external issuer, certification or signed observation feed required.

## Operation

Keep /etc/metis-bot/service.json in Dry-Run. Use examples/metis-service.json and examples/paper-balances.json for a fresh configuration. Put hypothetical balances in /etc/metis-bot/balances.json. Real accounts may be empty. Keep the public METIS_ACCOUNT_ADDRESS and RPC configuration. Read-only KuCoin credentials permit optional diagnostics. Preserve existing journal paths and SQLite state. Use the existing metis-bot.service and metis_cli menus 5 and 10. Paper inventory restarts from configuration and history persists. Both routes share inventory and depth. The strict threshold, 10 s quote life, 5 s cycle and 30 s default periodic refresh remain. Legacy second_leg_retries is ignored. The retry interval applies to service reads, never failed legs.

Normal still needs separate explicit owner authorization. A saved mode alone cannot grant it. No grant or credentials shipped. With authorization, direct wallet and Spot availability fund shared reservations. Chain 1088, Router, Factory, code presence, decimals, exact route, allowance, nonce and freshness checks remain. Prepare both legs before dispatch and journal each identity before its single send. Submissions are sequential and cannot be atomic across venues. No reversal, compensation, failed-leg retry, approval or transfer. A one-sided fill leaves exposure.

|Final NetSwap|Final KuCoin|Outcome|Balance action|
|---|---|---|---|
|Success|Success|COMPLETE|Immediate refresh|
|Success|Failure|INCOMPLETE|Immediate refresh|
|Failure|Success|INCOMPLETE|Immediate refresh|
|Failure|Failure|FAILED|Periodic refresh only|

An unknown identity stays pending across restart. Lookup uses only the original transaction hash or client order ID. A missing receipt/order is inconclusive. An interrupted unsent leg is recorded as not_submitted. Terminal partial exposure is incomplete. INCOMPLETE_FINAL distinguishes settled one-sided exposure from legacy unresolved INCOMPLETE holds. The journal stores finalized Swap event amounts, native fees including reverts, order fills and observed fees. No assumed conversion of native gas or stable exposure into realized USDT. Unknown realized P&L stays null and is excluded from actual totals.

## Offline evidence

From the checkout with the existing isolated environments, run

```sh
env -i HOME=/workspace/work PATH=../venv/bin:/usr/bin PYTHONPATH=. ../venv/bin/python tools/run_offline_tests.py
../venv/bin/python -m compileall -q .
../venv/bin/pip check
../corr-lint/bin/pyflakes $(git diff 673cfae 6103f29 --name-only --diff-filter=M | grep '\.py$')
git diff --check 673cfae HEAD
XDG_RUNTIME_DIR=/workspace/work/unit-runtime systemd-analyze --user verify ../unit-check/metis-bot.service
```

216 tests passed in 4.077 s with sockets blocked. Compilation, dependency consistency, changed Python lint and whitespace passed. Unit verification used a copy with the local interpreter substituted.

* test_metis_dual_pair and test_metis_service replace required fee files, gas samples and nonzero gas assertions with fixed costs across rates 0, 2, 3 and 5, unfunded simulation, unavailable reads, exact sizes and shared balances.
* test_final_integration and test_netswap replace mandatory pins with configured pair validation, preserving bad chain, missing code and route rejection.
* test_normal_ready replaces signed-feed tests with direct finalized events, reverts, absent receipts and the owner boundary.
* test_trade_execution replaces sequential hedge/requote expectations with single submissions, all four results, refresh counts, unknown recovery, nonce collisions and a direct adapter pipeline with mocked signing and submission timeout. Legacy HBAR remains inactive. Tests no longer infer realized USDT from METIS assumptions.

No outstanding offline implementation blocker identified. Actual provider availability, gas, fill behavior and realized profitability were not tested. If a submission lacks a conclusive venue record the reservation stays open for reconciliation.
