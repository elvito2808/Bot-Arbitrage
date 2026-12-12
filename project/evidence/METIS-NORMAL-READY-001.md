> Historical checkpoint. For current METIS operation use [the owner override](METIS-OWNER-SIMPLIFY-001.md). Its fee, authorization and settlement rules supersede conflicting procedures below.

# METIS-NORMAL-READY-001 | Offline delivery, Normal HOLD

[Owner scope](../missions/METIS-NORMAL-READY-001.md) · [Prior decisions and setup](METIS-PRODUCTION-001.md) · [Pair identities and derivation](METIS-DUAL-PAIR-CORR-001.md)

Recovered the working changes over PR 13 at 114c5dbdad87a8a17cc1aa9a542296a03797422e. Implementation 3e143b5a9106898575b89ae0d0d405746c8d06c0. The PR handoff records the inclusive documentation SHA. No main update, merge, VPS operation, real signing, order, approval, transfer or activation. Decisions 1–23 continue except for the paper prerequisites override. HBAR stays inactive.

## Requirement disposition matrix

|Scope|Delivered and checked offline|Outstanding|
|---|---|---|
|1 Recovery|Baseline matched branch and PR. Retained working implementation, prior journals and dual-pair design.|Owner review|
|2 Unfunded paper|metis_service, paper_trading and metis_paper_gas. test_metis_dual_pair and test_metis_service exercise four directions, unequal volume, shared depth and contention, stale quotes, unavailable reads, zero real inventory, sampled costs, migration and restart.|Actual provider coverage, authenticated fee policy and elapsed soak|
|3 Normal|metis_normal composes both route coordinators with one session, wallet, journal and Classic adapter. test_trade_execution exercises shared drain, uncertain outcomes and recovery. test_normal_ready covers grant, signed observations and RPC boundary. Pair tests retain real allowance and fee enforcement.|Independent evidence issuer and enforceable fee proof below. Fake boundaries do not certify live settlement.|
|4 Identity and economics|Pinned contracts, CREATE2, metadata, Router arithmetic and receipt checks plus metis_evidence. Prior pair evidence linked above.|Deployment, fee, valuation and movement verification below|
|5 Operations|Existing menus, both histories, reload, logging and systemd retained. Read-only diagnostics cover both assets and fee provenance.|Owner runbook below|
|6 Regression|202 baseline plus seven new tests, 209 passed. Only real paper prerequisites superseded. Zero allowance or failed wallet reads no longer veto simulated admission. Real checks retained.|No live claims|
|7 Publication|Mission, matrix and ROADMAP in PR branch. Verify by PR handoff.|Owner acceptance before merge|

### Execution and accounting

METIS/m.USDT and METIS/m.USDC use the same METIS-USDT book. Each exact size uses Router and reserve agreement, depth and a 10 s freshness limit. Paper uses hypothetical SQLite holdings, simulated allowance and nonce, atomic two-leg accounting and duplicate protection. Profit priority consumes shared inventory without shrinking orders. At most one successful fill per pair per cycle. Real wallet observations are diagnostic only. Gross prices remain useful without a cost. Require account taker data and verified quote currency, ceiling rounding, tax and discount policy for profit admission. Pre/post-gas paper figures are indicative and never realized.

Unsigned eth_estimateGas uses a size placeholder for nonce. If unfunded estimation fails, inspect up to eight recent Swap candidates from 256 blocks or supply /etc/metis-bot/paper-gas.json keyed by m.USDT and m.USDC then buy and sell, each a list of up to eight existing public hashes. Require successful canonical finalized Router calls matching method and path younger than seven days. Take the largest observed L2 gas units plus 25% rounded up, current gas price and unsigned L1 oracle estimate. Cache samples at most 60 s within age limit, reprice within quote lifetime. State changes, calldata and inclusion conditions may exceed that heuristic. Missing cost blocks admission. Check logged hash and expiry. Never use this model as a Normal ceiling.

Normal requires a separate expiring service-manager grant bound to chain 1088, wallet, UID and config digest. Saved mode alone cannot grant access. The shipped unit has no grant. Independent real refresh and startup journal reconciliation precede admission. Shared reservations and serialized nonce protect pending work. Persist intent before send, check DEX limits and fee envelope, reconcile finalized receipt, then hedge exact volume with Classic FOK under the loss policy (0.15 and three second-leg retries in example). Unknown or partial outcomes require attribution by original identity, never blind replay. Drain on stop and retain unresolved journal entries across restart. Require complete movements and valuations before counting realized profit.

### External evidence still required

* Compare the prior pinned chain, Router, Factory, wrapped native, both stable tokens and pairs against verified source and two independent finalized RPC reads. Use eth_getCode for runtime hashes, eth_getStorageAt for proxy implementation and admin slots where applicable, and eth_call for Factory getPair, token0/token1, decimals and reserve/Router agreement. Verify implementation ABI and fee behavior against existing finalized calls. Reject mismatches or unknown upgrades.
* [Metis state transition](https://github.com/MetisProtocol/mvm/blob/aec14aec8a8d08a19ce731ee273cb55fd9975547/l2geth/core/state_transition.go) accounts for L1 separately. Compare the [receipt API](https://github.com/MetisProtocol/mvm/blob/aec14aec8a8d08a19ce731ee273cb55fd9975547/l2geth/internal/ethapi/api.go) with existing success and revert records using check_netswap.py --transaction HASH. Obtain protocol proof of a maximum including delayed and reverted inclusion for the actual transaction type. L2 gas limit times price alone is insufficient. No such L1 guarantee established. If unsupported, keep Normal disabled pending a different enforceable mechanism.
* Compare [Classic contracts](https://github.com/Kucoin/kucoin-universal-sdk/blob/c2f39bdb8b7d5f31cfb3fd532f9baf2f09fd8f12/spec/rest/api/openapi-spot-order.json) with account permissions, UID, symbol increments, actual fee response and existing client-ID order, fills, holds and ledger pages. Reconcile all pages against before/after balances and canonical chain movements. Require independent side-specific stable and native valuations. Missing historic examples remain unverified.
* VerifiedSite consumes an external Ed25519 verifier's base64 payload and signature at /run/metis-bot/normal-evidence.json with at most 10 s validity. See metis_evidence.py for exact account, deployment, fee and attribution fields. No trusted issuer, complete cursor history or site secrets supplied. A signature cannot establish an unsupported protocol guarantee. Do not manufacture evidence.

### Owner-only unfunded validation

Use the linked production setup and rollback procedure including stopped-state backups, original journals.json, verified deployment file, public wallet and General read-only account. Preserve existing config and history. For a fresh install use examples/metis-service.json and examples/paper-balances.json under /etc/metis-bot as service.json and balances.json. Keep Dry-Run, enable both pairs, set unequal amount values and nonzero hypothetical METIS and stable inventories on both venues. Keep real accounts empty. Use 5 s cycle/retry and 30 s refresh. Protect readonly.env and restrict config to root and service group. Supply account-fees.json only with the evidence and expiry specified in the prior setup. No trading keys.

Run as administrator after verifying the checkout and saved mode. Use systemd-compatible readonly.env. Skip directory creation if already provisioned with appropriate permissions.

```sh
cd /opt/metis-bot
.venv/bin/python -m pip install -r requirements.txt
sudo install -d -o metis-bot -g metis-bot -m 0750 /var/lib/metis-bot
sudo install -m 0644 deploy/metis-bot.service /etc/systemd/system/metis-bot.service
sudo systemctl daemon-reload
for tool in check_netswap.py check_kucoin.py; do
  set --
  if [ "$tool" = check_kucoin.py ]; then set -- --balances; fi
  sudo systemd-run --wait --pipe --collect -p User=metis-bot -p UMask=0077 \
    -p EnvironmentFile=/etc/metis-bot/readonly.env -E PYTHONPATH=/opt/metis-bot \
    /opt/metis-bot/.venv/bin/python "/opt/metis-bot/tools/$tool" --log-dir /var/lib/metis-bot/logs "$@" || break
done
```

Resolve diagnostic failures before service validation. Confirm zero real balances, both route prices, sample age and actual fee policy. Then use the following at the appropriate checkpoints.

```sh
sudo systemctl enable --now metis-bot.service
systemctl status metis-bot.service --no-pager
sudo journalctl -u metis-bot.service --since today
sudo .venv/bin/python metis_cli.py
# After several days and a history snapshot
sudo systemctl restart metis-bot.service
sudo .venv/bin/python metis_cli.py
sudo systemctl disable --now metis-bot.service
systemctl is-active metis-bot.service
```

Verify SSH independence and enabled boot policy. Inspect /var/lib/metis-bot/logs/METIS daily for both directions, depth, TTL, fee gaps, threshold, inventory contention and connection retries. Compare menus 5 and 10 and paper.sqlite3 history across restart. Simulated inventory reinitializes from configuration. Confirm inactive stop and unchanged real holdings. Retain redacted timestamps, reasons, totals and errors. Owner must review several elapsed days and explicitly accept before merge. Funding and activation require later separate decisions.

### Reproduction from repository root

```sh
env -i HOME=/workspace/work PATH=../venv/bin:/usr/bin PYTHONPATH=. ../venv/bin/python tools/run_offline_tests.py
../venv/bin/python -m compileall -q .
../venv/bin/pip check
../corr-lint/bin/pyflakes $(git diff --name-only 114c5db 3e143b5 | grep '\.py$')
git diff --check 114c5db HEAD
XDG_RUNTIME_DIR=/workspace/work/unit-runtime systemd-analyze --user verify ../unit-check/metis-bot.service
```

Socket-blocked unittest run 209 tests in 4.232 s, OK. Compilation, dependency consistency, changed Python lint and whitespace clean. Unit verification used a copy with local interpreter path substituted. Three simulated days use an advanced clock. No elapsed VPS soak or real provider acceptance was performed.
