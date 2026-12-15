# METIS-LOG-FORMAT-001 | PR 13

[Owner request](https://github.com/elvito2808/Bot-Arbitrage/pull/13#issuecomment-7654032119) · [Registered text](../missions/METIS-LOG-FORMAT-001.md)

Baseline dab8e2096a1b9a70816b744b7f3243a26d7fd4b3 verified against the remote branch and PR before edits. Implementation 816306a9e4266bcd29cfc8884974d2b20659f3a6. The PR delivery comment records the verified inclusive SHA.

The METIS service logs one INFO summary per assessment. Prices use exact-volume Router and depth amounts before incremental fees. Router prices retain embedded costs. The purchase amount includes fees and the sale amount is net of fees. Dry-Run uses the existing estimated profit. Normal reports the original fee-adjusted plan limits and their combined cash floor. Formatting alone limits prices to eight places and amounts to six.

The full example in tests/test_metis_dual_pair.py asserts the requested nine lines in order. Separate KuCoin lines identify each route and size when needed. Missing observations show unavailable. Disabled pairs are named. Incomplete cycles cannot report No Arbitrage. Eligibility is distinct from execution. Normal can select a plan before checking the other directions, so those directions remain unavailable. Reconciliation emits no new price cycle. The summary adds no venue requests. Existing timestamp/metadata formatting, trade and balance logs and error reporting remain. Calculation breakdowns moved to DEBUG.

## Offline verification

230/230 passed in 2.249 s with sockets blocked. Tests cover exact order, rounding, both directions, residual pool cost, disabled and unavailable pairs, unequal amounts, blocked paper execution, Normal planning, ambiguous submission and original identity recovery. The prior detailed-log assertion now checks DEBUG. Compilation, Pyflakes, pip check and whitespace checks passed.

```sh
env -i HOME=/workspace/work PATH=../venv/bin:/usr/bin PYTHONPATH=. ../venv/bin/python tools/run_offline_tests.py
../venv/bin/python -m compileall -q .
../corr-lint/bin/pyflakes $(git diff --name-only dab8e20 816306a | grep '\.py$')
../venv/bin/pip check
git diff --check dab8e20 HEAD
```

No deployment, live checks, VPS actions, real signing, orders, transfers or Normal activation. PR remains unmerged. Owner deploys later. No configuration migration.
