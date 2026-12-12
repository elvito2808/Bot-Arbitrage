# METIS-PRODUCTION-001 delivery to Project Agent 0

The METIS-only service and operator controls passed offline verification. Real Normal execution and VPS verification remain on hold. The service constructs read transports for NetSwap and one shared KuCoin Classic client. Hypothetical fills use SQLite. The real execution coordinator was exercised with synthetic providers, including crash recovery and attributed settlement. No live venue, VPS, wallet, order, approval or transfer was used.

## Revisions and verification

| Revision | Result |
| --- | --- |
| Protected main at inspection | `6d1beccb1365ddb5352aa3fbbf7dd2fa9f361aec` |
| Mission baseline, PR #13 | `122eb1a6e113be14d4a3bb99273c7983d8c784eb`, 181 passed |
| Implementation | `b57f9c012c20a64c87276ddb5bc630186f25e0a9`, 191 passed, zero failures or errors in 5.410 s |

A separate clean worktree started at the mission SHA. The first run with the base Python produced 11 test-module import errors from missing dependencies. Installing the pinned requirements in a Python 3.12 virtual environment resolved them. During implementation one legacy test expected automatic approval. The allowance tests now require a blocked buy, zero signing and continued sell eligibility. HBAR library regression tests exercise the legacy runner in isolation. Operator entry points select METIS.

Commands from the release worktree:

```sh
python -m venv ../venv
../venv/bin/pip install -r requirements.txt
env -i HOME=/workspace/work PATH=../venv/bin:/usr/bin PYTHONPATH=. ../venv/bin/python tools/run_offline_tests.py
../venv/bin/pip check
../venv/bin/python -m compileall -q .
git diff --check HEAD^ HEAD
```

The same socket-denied runner was used on baseline and implementation. Linux seccomp denies both socket and socketpair before discovery. Fixtures use synthetic credentials, exchange responses and wallets. Dependency installation and repository publication were separate from the test process. Dependency, compilation and whitespace checks passed. The system-manager unit verifier could not create /run/systemd in the build environment. User-mode static verification passed with the installed Python path substituted in a temporary unit copy. The unit was never loaded or started.

```sh
mkdir -p ../unit-check
mkdir -p -m 700 ../unit-runtime
sed 's|/opt/metis-bot/.venv/bin/python|/workspace/work/venv/bin/python|' deploy/metis-bot.service > ../unit-check/metis-bot.service
XDG_RUNTIME_DIR=/workspace/work/unit-runtime systemd-analyze --user verify ../unit-check/metis-bot.service
```

## Owner decision evidence

| # | Behavior and verification |
| --- | --- |
| 1 | The systemd process owns the worker. The menu runs separately. The exit and HBAR menu test records only the requested status call. |
| 2 | The proposed unit installs under multi-user.target, uses a dedicated service identity, persistent state and SIGTERM shutdown. Static unit and duplicate-owner tests passed. Actual boot remains unverified. |
| 3 | The refresh and assessment loops use interruptible event waits and have no retry count limit. Default retry is 5 s. A synthetic exchange failure followed by a successful fill attempt exercises reconnect. |
| 4 | A failed balance poll clears the frame. Missing or expired frames block assessment. Canonical-block and current-book checks guard use of cached quotes. Durable execution intents survive loss of transport. |
| 5 | NetSwap planning rejects a buy below required allowance or above its cap. The sell remains eligible. The service logs direction failures. NetSwap signing accepts swaps to the router only. |
| 6 | Both sides carry monotonic deadlines. Paper admission checks them inside the SQLite transaction. Coordinator guards run before preparation and dispatch. See snapshot expiry and stale-plan tests. |
| 7 | METIS retains the original bounded FOK plan for the matching residual. Expiry or a changed book triggers repricing. Tests exercise both branches, residual-only retries, unknown lookups and max-loss blocking. |
| 8 | The service loads balances.json before the first paper cycle. Both hypothetical legs commit in one transaction. |
| 9 | The CLI totals recorded paper P&L across days and sessions. With a configured execution journal it separately totals attributable actual P&L. |
| 10 | CLI writes use a file lock, validated temporary file and atomic replacement. Runtime controls are read between cycles. Balance timer and infrastructure changes take effect after restart. Invalid edits preserve the prior file. |
| 11 | A changed saved mode requires inactive systemd state, exclusive service ownership and resolved configured journal history. Real Normal has an unconditional service gate. Tests cover active service and missing journal evidence. |
| 12 | Paper funding checks use full principal, required reserve and modeled fees. Unfunded directions are logged and skipped. Automatic top-up is absent in the service. |
| 13 | Exclusive account use is unknown. Wallet and Classic account resources use their established canonical scopes. Local ownership cannot fence external spending. |
| 14 | Boot reads the saved mode. Dry-Run reconciles configured prior execution journals read-only before starting. An isolated paper installation can run without execution journals. Saved Normal blocks before provider startup. |
| 15 | The coordinator uses shared BalanceManager admission and durable intent/nonce ownership. Tests cover concurrent conflicts and disjoint resources, duplicate identities and invalidated refreshes. |
| 16 | Initial balances and allowance precede quotes. An independent thread polls full venue balances. A paper fill triggers an immediate refresh. Invalid or replaced observations block admission. |
| 17 | Service start resets paper inventory from current configuration while preserving trades. A replayed observation stays deduplicated. A two-leg fill, restart and lifetime total are tested. |
| 18 | Paper results account for measured L1/L2 estimated gas and reviewed KuCoin fee policy. Missing cost evidence blocks fills. Actual exact net, unknown terminal P&L and unresolved trade IDs appear separately in the CLI. |
| 19 | Stop interrupts waits, closes new admission and joins the polling thread. Existing coordinator tests exercise bounded drain and preserved unknown intent across restart. Paper writes are atomic. |
| 20 | Amount is validated before startup and passed unchanged to NetSwap and both KuCoin sides. The snapshot test checks the first quote in native atomic units. Depth and funding failures retain configured volume. |
| 21 | Balance timer defaults to 30 s. It runs independently of cycle pacing. The service test runs both timers with a temporary exchange failure. |
| 22 | Dry-Run logs balance and allowance differences, checks funding against the latest observations and uses a separate paper inventory. Coordinator tests cover unrelated movements, shared credits, conflicting holds, stale evidence and retained reservations. Real attribution remains a production gate. |
| 23 | Development and verification completed offline. Protected-main publication proceeds through PR #13. No VPS test or activation was performed. |

The service fetches the DEX quote before the opposing KuCoin book. It caches the immutable pair for at most 10 s and honors the earlier source expiry. The next cycle waits from the end of the last one. The service uses REST depth for METIS-USDT. It does not subscribe to HBAR. NetSwap trade planning and the Classic FOK adapter retain exact configured volume, the 0.15 USDT default maximum loss and up to three second-leg retries. Paper results are explicitly hypothetical. Realized Normal amounts require attribution before release.

## Changed files

- Service and controls: `metis_service.py`, `metis_cli.py`, `deploy/metis-bot.service`, `examples/metis-service.json`, `main_bot.py`, `kucoin/__main__.py`, `tools/check_kucoin.py`.
- Execution and accounting: `dex/netswap/execution.py`, `dex_execution.py`, `kucoin/execution_transport.py`, `execution_journal.py`, `trade_execution.py`, `paper_trading.py`.
- Verification: `tests/test_metis_service.py`, `tests/test_trade_execution.py`, `tests/test_execution_adapters.py`, `tests/test_netswap.py`, `tests/test_arbitrage_simulation.py`, `tests/test_final_integration.py`, `tests/test_worker_coordination.py`. The evidence commit also updates ROADMAP.md and this file.

## Outstanding production evidence

1. Independently corroborate router, factory, pair, METIS and m.USDT runtime hashes, deployed ABI, proxy/implementation status, token semantics and canonical chain 1088 route at the deployment used. Dry-Run route checks can operate without a pin manifest. Normal requires independent evidence.
2. Establish an enforceable L1 charge maximum for the exact submitted transaction, plus L2 gas and price bounds, confirmed/pending nonce agreement and an independently supported native-to-USDT valuation. A gas estimate or a historical oracle observation cannot establish an enforceable L1 cap. The injected bounded-fee provider remains unavailable for production.
3. Verify Classic account UID/key association, permissions, per-side fee asset, increments, rounding, actual taker rate, taxes and discount status. The service accepts a reviewed quote-denominated, no-discount, tax-free fee policy only for paper valuation. Other policies require provider evidence.
4. Bind canonical finalized receipts, actual asset deltas and L1/L2 fees to the recorded signed hash, wallet, chain and nonce. Bind complete paginated fills, fees, held balances and ledger movements to the same KuCoin order/client identity. Prove coverage of unrelated movements over both observation intervals. The live settlement source, full production execution wiring and independent account audit are outstanding. Unknown settlement retains its hold.
5. Owner VPS observations, protected PR checks/review and separate authorization are still required before any real activation. A green offline suite does not establish venue behavior or systemd boot behavior on the target.

## Owner-only VPS procedure after separate authorization

Use an isolated Ubuntu Dry-Run installation. Record the reviewed commit, current unit and config, and a consistent backup of persistent state and every existing journal while the prior service is stopped. Keep backups private. Use a dedicated metis-bot service account, root-owned code under /opt/metis-bot and root-managed /etc/metis-bot. Install pinned dependencies in /opt/metis-bot/.venv. Use a read-only Classic key. The only Metis wallet input is its public address.

1. Copy examples/metis-service.json to /etc/metis-bot/service.json and examples/paper-balances.json to /etc/metis-bot/balances.json. Set the approved exact volume and hypothetical balances. Set mode to Dry-Run. Supply METIS_ACCOUNT_ADDRESS and KUCOIN_API_KEY, KUCOIN_API_SECRET, KUCOIN_API_PASSPHRASE and KUCOIN_API_KEY_VERSION in the root-protected readonly.env used by systemd. Supply METIS_DEPLOYMENT_FILE only with independently verified pins. Never put secrets in Git or logs.
2. Where there is prior execution history, create /etc/metis-bot/journals.json with saucerswap, netswap and kucoin keys pointing to the three existing journal files. Grant the service read access. Preserve all history. Missing, damaged or unresolved journals must be investigated. Never substitute newly created empty journals. A saved mode change needs these records.
3. Supply /etc/metis-bot/account-fees.json only after verifying the actual fee account. Fields are api_key_sha256 (lowercase hexadecimal SHA-256 of the read-only API key), symbol (METIS-USDT), fee_currency (quote), ceiling_rounding, tax_free, discount_disabled (each true only with evidence) and expires_unix (numeric UTC expiry of that evidence). Missing or unsupported policy blocks paper fills. Protect these files and allow the service to read them.
4. From /opt/metis-bot, run the following separately authorized checks with the read-only environment loaded. Use a writable diagnostic working directory for diagnostics that create local logs. These are instructions for a future owner session.

```sh
cd /var/lib/metis-bot
PYTHONPATH=/opt/metis-bot /opt/metis-bot/.venv/bin/python /opt/metis-bot/tools/check_netswap.py --rpc-only
PYTHONPATH=/opt/metis-bot /opt/metis-bot/.venv/bin/python /opt/metis-bot/tools/check_kucoin.py --balances
sudo install -m 0644 /opt/metis-bot/deploy/metis-bot.service /etc/systemd/system/metis-bot.service
sudo systemctl daemon-reload
sudo systemctl enable --now metis-bot.service
systemctl --no-pager status metis-bot.service
/opt/metis-bot/.venv/bin/python /opt/metis-bot/metis_cli.py
```

Create /var/lib/metis-bot owned by metis-bot before standalone diagnostics if systemd has not created it yet. Run diagnostics as the service user so log files remain writable. Use a suitably authorized local operator for systemctl controls and root-managed config edits. Inspect logs/METIS/arbitrage_bot.log, trades.log and errors.log under the state directory. Record connection, exact volume, funding, measured costs, quote age/expiry, outcome and stop behavior. Check menu 5 then 10 for history. Restart the Dry-Run service and verify inventory resets to configuration and historical totals persist. Redact keys, private account data and endpoints from shared evidence.

For rollback, stop and disable metis-bot.service, retain the current state/journals and logs, restore the reviewed prior code/unit/config and run systemctl daemon-reload. Keep the prior service stopped until its own operating authorization and account/journal reconciliation are confirmed. Never restore a stale journal over newer actions, release an unresolved hold manually or retry an uncertain order. Use the original client identity or transaction hash for read-only lookup.

## METIS-PRODUCTION-CORR-001 — NetSwap bounded-fee diagnostics

Project Agent 0 identified the undefined `fees` reference at baseline `a5b6c26c11b8cf621506d52e082ed0e2e735520c`. Codex reproduced it with the new regression and verified correction commit `ce62baa72ad7df2b629eabec219ea54282bb8cf9`. Agent 0's independent review found the defect. Independent rerun and acceptance of this correction are pending. [Corrective instruction](https://github.com/elvito2808/Bot-Arbitrage/pull/13#issuecomment-7620284086)

| Socket-denied run | Codex result |
| --- | --- |
| Baseline plus new regression, before fix | 192 tests run, two subtest errors. Successful BUY and SELL plans each reached the logger and raised `NameError: name 'fees' is not defined`. |
| Corrected implementation | 192 tests passed in 4.698 seconds, zero failures or errors. |

The logger now takes each fee from the validated `(intent, fee)` steps used by the plan. The regression captures DEBUG records for successful BUY and SELL plans and checks distinct L2 gas cost, L1 estimate and L1 ceiling values, the converted maximum cost in m.USDT and the returned profit. The suite also verifies rejection of insufficient or excessive allowance, missing L1 bounds and insufficient native reserve. Inspection of the nearby planner, execution adapter and coordinator identified a stale approval-success branch in the synthetic transport. The fixture now asserts that a submitted packet targets the swap router.

Verification commands from the worktree:

```sh
env -i HOME=/workspace/work PATH=../venv/bin:/usr/bin PYTHONPATH=. ../venv/bin/python tools/run_offline_tests.py
../venv/bin/python -m compileall -q .
../venv/bin/pip check
../corr-lint/bin/pyflakes dex/netswap/execution.py tests/test_netswap.py dex_execution.py trade_execution.py
git diff --check HEAD^ HEAD
XDG_RUNTIME_DIR=/workspace/work/unit-runtime systemd-analyze --user verify ../unit-check/metis-bot.service
```

All post-fix checks passed. Pyflakes also detected the undefined name before the fix. Unit verification used the temporary interpreter-path substitution documented above. Production holds still include independent deployment/ABI evidence, enforceable Metis L1 fee bounds, account-specific KuCoin fee policy, complete settlement attribution, VPS verification and separate real authorization. All venue tests used offline fixtures.
