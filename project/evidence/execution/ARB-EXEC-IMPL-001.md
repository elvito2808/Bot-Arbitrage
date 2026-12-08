# ARB-EXEC-IMPL-001 — Stage 8 offline delivery

Date 2026-12-08. Repository `elvito2808/Bot-Arbitrage`, branch `main`.
Release checkpoint CP-ARB-EXEC-REL-001, SHA `0608c894e8366a2b618da49d1a23e3a72a7be60c`.
Implementation SHA `085eb235be9d07005c83d84b69457957dea5525c`.

**Project Agent 0 handoff.** Compare the implementation and this delivery commit with the release checkpoint, rerun the socket-denied suite and review the recovery and activation boundaries below. This is Codex execution evidence. Independent review and owner acceptance are pending.

## Source inspection and discrepancies

W01 reviewed the roadmap, mission, previous review and acceptance records, relevant source bodies and baseline tests. The three design checkpoints describe targeted reviews. The remaining implementation inspection confirmed that existing SaucerSwap records can be terminal without actual cost or amounts, NetSwap's standalone reconciliation releases per-transaction holds, and KuCoin's standalone path intentionally treats any partial as anomalous. Those paths are preserved for their existing callers. Integrated execution reuses the native builder and record checks, Metis fee/intent planning and FOK depth/fill logic, while requiring complete actuals and a separate trade-level terminal disposition. The older journals provide no link between terminal venue records and outstanding opposite-side exposure. Any nonempty legacy journal therefore blocks integrated admission pending authoritative review.

The pinned Classic Spot schema documents authenticated HF routes, FOK fields and `lastId` pagination. It also describes an `orderId` filter as superseding other parameters. The transport follows the cursor and requires an empty terminal page, consistent IDs and totals, and no cursor/fill replay. A provider that repeats or cannot prove the complete result stays unresolved. Endpoint behavior and account-specific fee/account privileges require independent owner evidence. [Pinned KuCoin SDK schema](https://github.com/Kucoin/kucoin-universal-sdk/blob/c2f39bdb8b7d5f31cfb3fd532f9baf2f09fd8f12/spec/rest/api/openapi-spot-order.json)

Implementation references include the existing native/Hedera and Metis deployment evidence mechanisms and the Stage 5 research sources. No deployment hashes, fee observations or verified account identities were added. [SaucerSwap correction evidence](../saucerswap/SAUCERSWAP-CORR-001.md) · [NetSwap evidence](../netswap/NETSWAP-IMPL-001.md) · [KuCoin evidence](../kucoin/KUCOIN-IMPL-001.md)

## Verification

From the repository root, with the pinned dependencies installed:

```sh
PYTHONPATH=. python tools/run_offline_tests.py
python -m pip check
git diff --check 0608c894e8366a2b618da49d1a23e3a72a7be60c HEAD
```

At the release checkpoint, **105/105** tests passed. At delivery, **140/140** passed, including all **105 unchanged regressions** and **35 new tests** in `test_trade_execution` and `test_execution_adapters`. Linux seccomp denies both `socket` and `socketpair` before discovery, and the suite verifies EPERM. Dependency and whitespace checks passed. The integration test uses actual coordinator/adapter code with synthetic observations, keys, receipts, and ports. GitHub source retrieval and publication were separate from tests. No live connectivity, VPS tests, real signing, orders, approvals, transactions, or transfers were performed.

## Work package acceptance

| Package | Evidence |
|---|---|
| W01 | Read mission, prior review/acceptance records, relevant code and regressions. Release suite passed 105/105. Source discrepancies are recorded above. |
| W02 | `ExecutionJournal` stores frozen settings, one trade identity, ordered action identities/proofs and actuals before transitions. Unique venue identities and active-worker index prevent replay. Crash tests distinguish a venue's terminal record from trade settlement. |
| W03 | `SaucerExecution` reuses canonical lookup, native fee/body checks, signing, pinned deployment, account observation, association/allowance logic and independently injected freeze/KYC eligibility. Tests cover both key types, prerequisites, exact amounts and a mismatched hash. |
| W04 | `NetSwapExecution` reuses pinned quote/contract and approval checks, explicit token behavior evidence, nonce and signed intent. Receipt reconciliation checks chain, sender, target, nonce, canonicality, actual deltas and L1/L2 fee limits. The coordinator owns the hold through settlement. |
| W05 | `ClassicOrderPort` is separate from the read-only interface. Tests check fixed host, exact path/method/body signature, FOK only, separate lookup, pagination, duplicate cursor denial, known fills and revocation. `KuCoinExecution` requires verified account fee/currency/rounding/discount/tax evidence. |
| W06 | `BalanceManager` reserves all principal/fee resources and floors together. Tests cover disjoint concurrent grants, baseline contention on USDT/KCS, scoped stale-read rejection, funding before dispatch and balance observation before release. No reservation database. |
| W07 | Same-identity lookup after timeout and crashes. Durable sequence bounds retries to one initial send plus up to three further sends. Known first failure accounts for costs and has no market send. Every completion attempt rechecks price, residual, funding and loss limits. |
| W08 | Complete terminal partial fills can reduce the next exact-net FOK size. Incomplete or contradictory evidence stays unknown, including unsupported fee accounting. No reversal route. |
| W09 | Existing venue journals are opened without file creation. Integrity/schema checks, durable cross-venue links, restart lookup, between-leg crash and realized-outcome recovery are tested. Incomplete open exposure and unlinked legacy history remain blocked as detailed below. |
| W10 | `owned_execution` uses a fixed host-local lock independent of configuration, wallet aliases and journal paths. Second owner denial, close and reacquisition are tested. Cross-host ownership is a separate activation gate. |
| W11 | Actual Decimal cash deltas and separately valued native/KCS fees determine realized P&L. Prerequisite/failed transaction costs are included. Base-denominated fees are already reflected in net volume and pool fees in cash deltas. Incomplete trades have no realized value. |
| W12 | Existing per-worker log files and format are reused. Trade logger includes common trade ID, operation, venue identity, volume, fees, state and attempt. Simulation regression verifies empty trades log. |
| W13 | Activation evidence, ownership, readable/resolved journals and independent account audit are required. Checks run before signing and again before dispatch after persisting the action. Tests cover revoked authority and settings-only denial. CLI constructs no execution session. |
| W14 | 35 new tests cover the four routes at the coordinator, a complete HBAR adapter path and both directions for each DEX adapter, strict entry/exit loss boundaries, distinct prerequisites, partial FOK, retry exhaustion, crash boundaries, restart, state corruption, parallel holds, stale reads, ownership, STOP/RELOAD and actual fee accounting. All 105 regressions and socket assertions pass. |
| W15 | `main_bot.main` integrates the guarded execution binding for injected providers while ordinary CLI remains read-only. Persian README and roadmap document owner-only deferred read-only VPS checks and the outstanding gates. |

## Binding decisions

| Decision | Implementation and check |
|---|---|
| 68 | DEX-first in all four directions. `test_all_directions_dex_first_and_actual_pnl`. |
| 69 | Both plans must be fresh, fee-bounded and fully funded before the first send. Simulation uses its unchanged periodic read path. Stale plan/missing balance and synthetic end-to-end tests. |
| 70 | One atomic reservation for both principal and fee envelopes. Scoped refresh and parallel hold tests plus Stage 7 regressions. |
| 71 | Completion uses the aggregate loss bound after actual sunk costs, including below the initial threshold. Loss equality test. |
| 72 | Independent per-worker `max_loss` defaults to 0.15. Settings validation, frozen policy and headroom tests. |
| 73 | Definitive first failure records fees and refreshes before releasing; no second leg. First-leg and prerequisite failure tests. |
| 74 | Distinct retry identity only following definitive terminal state with known residual, fresh price and bound evidence. Partial and timeout tests. No automatic reverse. |
| 75 | Retry setting 0–3, default three after the first. Durable action count and exhaustion test. |
| 76 | 30-second timeout preserves the identity and hold. Repeated lookup and crash tests. |
| 77 | Opposite leg uses exact actual net less settled actual net, with FOK precision and minimum from the bounded depth helper. Residual and base fee tests. |
| 78 | Uncertain or incomplete trades hold resources and isolate the worker; shared affected resources are quarantined from dependent sends. Disjoint-peer and parallel tests. |
| 79 | Global startup blocks while restart lookups are unresolved. Known linkage supports terminal recovery or quarantine, with no automatic resend. Restart crash tests. |
| 80 | Local ownership is independent of config and account alias. No reservation database. Flock contention test. |
| 81 | STOP and queued RELOAD pause new admissions; an existing trade uses the frozen policy. Bounded shutdown drain preserves unresolved work. STOP, RELOAD and revocation tests. |
| 82 | Actual settled cash movements and deducted fees drive P&L. Separate assets are reserved even at stablecoin parity. Fees already embedded in volume/cash are not subtracted again. P&L and partial tests. |
| 83 | Per-worker logs include a common trade ID and independent venue identities, actuals and statuses. Existing log separation and no-fill Simulation tests. |
| 84 | Explicit activation separate from file settings, verified proofs and revocable guards. The shipped command has no activation or write-port configuration. |
| 85 | Integrated `main_bot` binding and Persian owner procedure. Read-only commands deferred until development completion and owner review. |

## Outstanding activation and recovery gates

- Independently verify deployed SaucerSwap ABI/alias, account and HTS association/freeze/KYC/custom-fee evidence, and canonical Hedera records. Verify NetSwap pool/ABI, token behavior, nonce, canonical receipts, actual deltas and enforceable L1 plus L2 fees. These DEX providers are injected contracts and have no shipped mainnet implementation.
- Verify Classic Spot account mode, fee denomination, rounding, tax, discount and live cursor semantics. The order transport is isolated and never constructed by the CLI. KCS-funded sells and unsupported fee/tax policies remain blocked.
- Existing unlinked journal rows block all admission until their obligations can be established independently. On restart the coordinator looks up durable pending identities and can finalize a known terminal trade after observing balances. Confirmed DEX exposure with an unresolved residual is quarantined for authoritative operator disposition. Restart submits nothing. There is no operator override or automatic cleanup of unknown history.
- The host lock fences cooperative processes using the same host mount namespace. Establish exclusive account ownership independently for any future deployment involving other hosts, containers, or external account users. The 15-second main shutdown budget can end before an injected provider's receipt wait completes. Durable intent is preserved.
- Delivery leaves Normal disabled. Independent stage acceptance, owner-only read-only VPS evidence, valid deployment and fees, resolved journals and separate owner authorization are required before any future activation.

## Exact changed paths

- `balance_manager.py`, `execution_journal.py`, `execution_model.py`, `trade_execution.py`
- `dex_execution.py`, `dex/netswap/config.py`, `dex/netswap/execution.py`, `dex/saucerswap/config.py`, `dex/saucerswap/native_execution.py`
- `kucoin/execution_adapter.py`, `kucoin/execution_transport.py`, `kucoin/orders.py`, `kucoin/transport.py`
- `hbar_simulation.py`, `main_bot.py`, `workers.py`
- `tests/test_execution_adapters.py`, `tests/test_trade_execution.py`
- `README.md`, `ROADMAP.md`, `project/evidence/execution/ARB-EXEC-IMPL-001.md`

The [Persian owner procedure](../../../README.md) covers the deferred VPS read-only checks and sanitized handoff.
