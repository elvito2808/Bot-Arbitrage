# CLI-NORMAL-FINAL-CORR-001

Reviewed HEAD `e4df31098e21373999d4c12007e6c42e1d1d2713` on refactor/cli-normal-simplify. [Review 6349673796](https://github.com/elvito2808/Bot-Arbitrage/pull/16#pullrequestreview-6349673796) on [PR #16](https://github.com/elvito2808/Bot-Arbitrage/pull/16). Base remains refactor/remove-saucerswap from open #15. Main inspected at b00069f.

## Decision record

مرجع تصمیم مالک، پاسخ مستقیم در گفت‌وگوی Codex در مأموریت `NORMAL-PNL-FIX-001`، گزینهٔ دوم پرسش «برای معاملات فاقد این نرخ چه سیاستی را تصویب می‌کنید؟» پیش از ثبت `e4df310` است. متن کامل پاسخ مالک در همان گفت‌وگو آمده است.

> تصویب ارزش‌گذاری گس با میانگین وزنی Fill واقعی KuCoin همان معامله و برابری ۱:۱ استیبل‌ها برای گزارش Normal

این مرجع پاسخ در گفت‌وگو است و پیوند عمومی مستقل در GitHub ندارد.

The operator sees a combined Normal subtotal and separate counts and amounts by recorded method. Exact independent leg valuation and calculated Fill VWAP results are distinguished. The latter values receipt gas using gross funds divided by filled METIS for the matched KuCoin order, with stablecoins at parity. This convention does not establish an independent gas exchange price. Legacy recorded amounts without a recognized method remain separately labelled. Unknown P&L stays excluded and an empty subtotal remains unknown. No settlement formula, database writes, execution policy or history changed.

## Status

An inactive unit can return exit 3 from systemctl status. Both option 4 paths and the NetSwap header now query ActiveState with systemctl show. Active, inactive, failed, activating and deactivating map to Running, Stopped, Failed, Starting and Stopping. Other states show Unknown. Failed commands remain errors. No state transition, credential check or journal update occurs.

## Verification

- python tools/run_offline_tests.py under seccomp passed 216/216 before and 219/219 after. All four DEX independence tests, removal and socket denial checks passed. Ruff (F,E9) and git diff --check passed.
- dex/netswap/cli.py contains the only runtime changes. tests/test_cli_normal.py and tests/test_metis_service.py retain the existing tests with expectations updated for read-only status dispatch. The first full run caught the obsolete systemctl status assertion in the latter.
- New tests/test_cli_status.py exercises both menus with simulated subprocess results and checks every command, failure handling and unchanged configuration. tests/test_normal_pnl.py verifies repeated reads, unchanged SQLite bytes, positive, negative, zero, legacy and unknown results.
- ROADMAP.md and project/evidence/CLI-NORMAL-FINAL-CORR-001.md record the decision and verification.
- Socket-denied DualRelay replay before and after gave two trades and 28.654244 USDT. NetSwap ended with 600 METIS, 4959.859568 m.USDT and 4969.894676 m.USDC. KuCoin ended with 0 METIS and 5098.900 USDT. Logs, balances and summary matched byte for byte with SHA256 3e19f8cf44614a21ac47cdb41e151e23ce2573d7524c6074ac3ed954df90b41c.
- No live venue requests, real signing, orders, transfers, approvals, Normal activation, VPS access, deployment or merge. Live systemd and provider behavior remain unverified. Ready for Agent 0 review only.
