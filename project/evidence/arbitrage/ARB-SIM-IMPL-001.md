# ARB-SIM-IMPL-001 delivery evidence

| Item | Result |
| --- | --- |
| Project | `elvito2808/Bot-Arbitrage`, `main` |
| Design baseline | `3e5322c9aae4b2308a024b50880ca23aed63569c` |
| Authorized checkout | `44773e720f2d8bc844489c2d4dfeba4e05615016` |
| Implementation | `24ec8bf95fdabf67d11cf03fe22a414871fe90c7` |
| Delivery | The subsequent commit containing this evidence |
| Scope | Common opportunity calculation and first integrated HBAR Simulation. Stages 7 and 8 remain deferred. |

## Acceptance and changed paths

| Authorized behavior | Delivery and evidence |
| --- | --- |
| Decisions 1–48 | Preserved the existing DEX and Classic Spot clients, inputs, fee conventions, logs and standalone entry points. HBAR remains 10,000, standalone METIS 50, with 10-second pacing and 5-second quote freshness. HBAR comparison and the existing guarded native path now both use strict `profit > threshold` semantics. No new configuration layer or dependency. |
| 49 — HBAR first | `main_bot.py --integrated-hbar` runs one HBAR Worker and the existing KuCoin feed restricted to HBAR-USDT. The Worker obtains the SaucerSwap Router quote before taking a coherent KuCoin book, then evaluates both directions. NetSwap integration is absent. A synthetic METIS pair exercises venue-neutral calculations only. |
| 50 — bounded profit and partial subtotal | `arbitrage.py` validates common per-side full-volume legs and evaluates bidirectional observed and conservative results. The Worker uses router limits and shared KuCoin worst-depth tick bounds. USDC, USDT and m.USDT are valued 1:1. Embedded pool costs stay in the Router quote. A base fee changes required gross base at exact target net, a stable fee changes totals once, and valued KCS requires its own balance on buys. KCS sells with unbounded fee remain partial. Below-threshold, indicative, evidence-qualified hypothetical, insufficient funds and partial/unknown outcomes have separate statuses or funding/evidence fields. No outcome is an execution instruction. |
| 51 — periodic balances only | `hbar_simulation.py` maintains independent timestamps and expiry for available DEX and KuCoin balances. Reads occur at startup and every 300 seconds, separate from the 10-second opportunity cycle. Failed refresh invalidates the old observation, and held funds never count. It checks exact stable/base debits, native fee bounds when available, 10 HBAR reserve and the 5000 USDC allowance policy. Missing association, prerequisite fee evidence, and unknown fee denomination prevent a sufficient result. |
| 52 — retain profit when funds are insufficient | The engine computes economics independently of the funding outcome and reports known shortages without removing a defensible calculated profit. When only part of the costs are known, the Worker retains the partial subtotal and identifies missing costs. |
| Read-only lifecycle | The owner entry point has no signer, native execution port or KuCoin order port. Manual reload takes the existing cycle lock, rejects Normal and restart-only changes, and applies a single volume to both venues. SIGINT/SIGTERM stop the Worker and feed. The existing Zilliqa-style log handlers are reused without simulated trade entries. |

Changed paths include `arbitrage.py`, `hbar_simulation.py`, `main_bot.py`, `workers.py`, `kucoin/client.py`, `kucoin/orders.py`, `dex/saucerswap/native_execution.py`, `tests/test_arbitrage_simulation.py`, `README.md`, `ROADMAP.md` and this report. The KuCoin change shares the same read-only FOK bound calculations with its existing offline order planner and adds an optional symbol restriction to the existing feed. The SaucerSwap native change is limited to strict threshold equality and leaves its safety and journal logic intact.

Reference review covered the authorized roadmap, existing code and fixtures, the prior conditional DEX and KuCoin reviews, and Zilliqa's file rotation and error logging at `261789ebba51694b783dd17710805528d9275019`. No new external API contract was assumed. [SaucerSwap independent review](../saucerswap/SAUCERSWAP-REVIEW-002.md) · [NetSwap independent review](../netswap/NETSWAP-REVIEW-001.md) · [KuCoin delivery](../kucoin/KUCOIN-IMPL-001.md) · [KuCoin independent review](../kucoin/KUCOIN-REVIEW-001.md) · [Zilliqa log setup](https://github.com/elvito2808/arbitragebot/blob/261789ebba51694b783dd17710805528d9275019/main_bot.py)

## Test evidence

Executed on Python 3.12 with the existing environment dependencies. The baseline passed **65/65**. Final results were **19/19** stage tests and **84/84** full-suite tests. All tests used the existing Linux seccomp socket-denial runner or invoked its guard before discovery. Dependency consistency and Git whitespace checks passed.

```sh
/tmp/mission-venv/bin/python -m tools.run_offline_tests
/tmp/mission-venv/bin/python - <<'PY'
import unittest
from tools.run_offline_tests import deny_sockets

deny_sockets()
suite = unittest.defaultTestLoader.discover("tests", pattern="test_arbitrage_simulation.py")
assert suite.countTestCases() == 19
raise SystemExit(not unittest.TextTestRunner().run(suite).wasSuccessful())
PY
/tmp/mission-venv/bin/python -m pip --disable-pip-version-check check
git diff --check 44773e720f2d8bc844489c2d4dfeba4e05615016 HEAD
```

No test failures remained. The stage suite exercised both directions, strict threshold equality and adjacent values, embedded and separate fees, exact net base-fee sizing, KCS valuation and funding, unknown native/HTS and approval costs, stale and mismatched quotes, missing/held funds and reserve shortages, independent periodic refresh and failure, manual reload, restricted feed lifecycle and sanitized Simulation logs. The final regression includes existing WS/REST recovery and DEX execution guard fixtures. No live connectivity, VPS, owner diagnostic, signing, order, approval, transaction or transfer test was run.

## Owner-only VPS verification, deferred until all development stages finish

1. Follow the README dependency and socket-denied offline test instructions. Configure the HTTPS Hedera relay and public wallet. Verify the fixed pool alias against independent explorer evidence before setting `HEDERA_VERIFIED_POOL_ALIAS`. Keep any relay/auth credentials in local `.env`. A private wallet key is unnecessary.
2. Prepare a local `hbar.json` with volume `"10000"`, profit threshold `"0.15"`, interval `10`, enabled `true`, log level `"INFO"` or `"DEBUG"`, and mode `"Simulation"`. Run:

   ```sh
   .venv/bin/python -m main_bot --integrated-hbar --settings hbar.json
   ```

   Optionally add `--kucoin-balances` with a General/read-only KuCoin Classic Spot API key configured locally. The public feed needs no KuCoin API key. Send `kill -HUP <pid>` after a valid settings edit, and use Ctrl-C or `kill -TERM <pid>` to stop.
3. Inspect `logs/HBAR/arbitrage_bot.log` and `errors.log` for actual connection state, wallet, balances and age, volume, depth source, both route results, assumptions and shortage/unknown reasons. The Simulation path does not write to `trades.log`. Share sanitized observations only. Do not share relay URLs containing tokens, access keys or signed headers.

## Deferred requirements

The shipped runner has no complete native fee provider. An unsigned relay gas diagnostic is partial and the 1 HBAR cap is a policy limit. The shipped KuCoin comparison assumes an indicative quote-denominated fixed rate and cannot attest account fee currency, rounding, KCS settings, taxes or discounts. Synthetic complete evidence is available through narrow read-only interfaces for test purposes. Live provider evidence is still required for deployment ABI, fixed-pool identity, native and HTS fee/prerequisite coverage, account policy and canonical settlement. All previously recorded NetSwap fee and deployment requirements, shared reservations and multi-worker execution sequencing are deferred. Normal remains disabled. Independent review follows delivery.
