# NORMAL-PNL-FIX-001

[PR #16](https://github.com/elvito2808/Bot-Arbitrage/pull/16) remains stacked on #15, base branch refactor/remove-saucerswap. Reviewed HEAD 3743d02060372cd18a72b5166c2ec9a5932a2199, review 6349502735. Branch refactor/cli-normal-simplify. Ready for independent review only.

## Cause and accounting

The paired terminal branch always wrote NULL and logged no realized result. The direct adapter also lacks an independent pre-trade conversion rate. The owner explicitly approved same-order KuCoin fill VWAP for METIS gas and 1:1 m.USDT and m.USDC parity for Normal reporting. This supersedes the earlier prohibition on these conversions in METIS-OWNER-SIMPLIFY-001. Values reflect that accounting convention. No gas conversion trade occurs.

Both successful legs must match each other and the frozen positive size with opposite cash signs. NetSwap uses finalized Swap amounts including pool impact. KuCoin validates fills against order totals. Its signed cash already subtracts the observed USDT fee. Adding that fee back solely to recover absolute gross funds yields VWAP = abs(cash + fee) / filled METIS. The direct result is swap cash + order cash − (gas METIS × gross funds / filled METIS). The receipt supplies gasUsed × effectiveGasPrice plus separate L1 after Shanghai, with L1 embedded before Shanghai. Missing required L1 leaves reconciliation unresolved. Existing independently exact leg values can be summed directly. Bounded valuations cannot establish realized profit.

The existing active-only journal update commits realized and disposition together under admission control. Trade ID, operation IDs, observed legs, order ID and valuation inputs remain linked. Restart reuses durable actuals. No migration or backfill. Unknown financial results remain NULL. Failed, one-sided and partial executions receive no attributed profit. Pending operations remain unresolved. BOT-ARBITRAGE → NetSwap → Profit reports paper separately, counts known and unknown terminal results, identifies incomplete exposure, failures and unresolved IDs, and shows unknown for an empty actual subtotal.

## Independent examples in USDT

Two fills of 0.25 at 0.8 and 0.75 at 1.2 yield 1.10 gross for 1 METIS. Actual KuCoin fee is 0.004. L1 0.001 plus L2 0.002 METIS costs 0.0033 USDT. No additional pool or decision fee applies.

| NetSwap side | Arithmetic | Realized |
|---|---|---:|
| Buy m.USDT route | 1.10 − 0.004 − 0.90 − 0.0033 | 0.1927 |
| Sell m.USDT route | 0.98 − 1.10 − 0.004 − 0.0033 | −0.1273 |
| Buy m.USDC route | 1.10 − 0.004 − 1.0927 − 0.0033 | 0 |
| Sell m.USDC route | 1.20 − 1.10 − 0.004 − 0.0033 | 0.0927 |

## Verification and files

- python tools/run_offline_tests.py under seccomp socket denial passed 209/209 before and 216/216 after. All previous tests retained. Seven new tests cover four directions, missing fee, independent valuation and mixed history. They exercise SQLite, unknown then restart, duplicate finish rejection, single sends and CLI totals. Existing tests cover Dry-Run send isolation, nonce, locks, DEX independence and both failure directions.
- tests/test_trade_execution.py adds persisted outcome assertions and corrects three obsolete NULL expectations exposed by the first full run. Both directions yield 101 − 100 − 0.1 − 0.2 = 0.7. Parallel trades each earn 1. The direct pipeline earns 50 − 0.047 − 40.140432 − 110 × 10⁻¹⁸ = 9.81256799999999989.
- tests/test_final_integration.py now checks missing required L1. tests/test_normal_pnl.py is new.
- DualRelay replay with socket denial matched the previous captured logs, balances and paper summary byte for byte (SHA256 3e19f8cf44614a21ac47cdb41e151e23ce2573d7524c6074ac3ed954df90b41c). Two trades, 28.654244 USDT. NetSwap balances 600 METIS, 4959.859568 m.USDT, 4969.894676 m.USDC. KuCoin balances 0 METIS and 5098.900 USDT.
- ruff check --select F,E9 . and git diff --check passed.
- Runtime changes are trade_execution.py, dex/netswap/adapter.py and dex/netswap/cli.py. Documentation changes are ROADMAP.md and this report. No files deleted.
- No live venue requests, real signing or trading, VPS access, activation, merge or deployment. Real fills and provider behavior remain unverified. Stable depegs and the cost of later replacing gas can differ from the approved accounting values.
