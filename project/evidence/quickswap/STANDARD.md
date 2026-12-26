# DEX-POLYGON-QUICKSWAP-V2-001 — Evaluation of DEX DEVELOPMENT STANDARD v0.1

Reviewed 2026-12-18 UTC against the owner-supplied draft and repository baseline
`ee3c751d2bc27ccd3efb953c649233394765bb0b`. These are recommendations for Agent 0.
The draft remains unchanged. Compatibility below refers to technical design and
published code. Deployed implementations, live responses and owner acceptance
require separate evidence.

## Findings by section

| § | Usefulness, clarity and fit | Evidence, effort and suggested change |
|---|---|---|
| 1–2 | Clear, useful scope and simplicity rules. Compatible. | Excluding production scheduling and signing kept the exercise small. Retain the separation between published source and observed behavior. |
| 3 | Clear for one deployment. Future pair identity is ambiguous. | `polygon_quickswap_v2` identifies the deployment. The roadmap also records per-route identities. Specify how pair identity is recorded before adding another route to avoid later renaming. |
| 4 | Useful inputs. A symbol alone is ambiguous. | The supplied Polygon USDC address identifies the intended asset even when issuers or bridges share a ticker. Add a field for bridge origin and verification source. This adds a metadata check. |
| 5 | Compatible with the shared Web3.py provider. Method list needs adaptation. | [ReadOnlyRpc](../../../rpc.py) permits block reads and gas price but excludes priority-fee queries. Reuse avoids another transport. Document the allowed methods and unsupported-provider behavior per chain. |
| 6 | Useful checks. Evidence requirements for proxies need detail. | Explorer retrieval returned HTTP 403. Upstream interfaces and nonempty runtime code cannot establish which implementation a proxy uses. Record implementation address, block, verification source and upgrade checks separately. This adds research and possible follow-up reads. |
| 7 | Clear and compatible with the [Pair invariant](https://github.com/QuickSwap/QuickSwap-core/blob/27a8426ac90e4f34862483d6338b5febc79d99e0/contracts/UniswapV2Pair.sol#L179-L182). | Subtracting three units per thousand of input confirms the published constant-product fee. Record where the fee is enforced. NetSwap's Factory fee lookup is incompatible here, saving one read. |
| 8–9 | Highly useful. Both direct formulas match the [library](https://github.com/QuickSwap/QuickSwap-periphery/blob/522a94168b0814d0776d834119df377f03898807/contracts/libraries/UniswapV2Library.sol#L57-L76). | BUY always adds one, including exact division. Include a divisible test vector. Comparing both direct quotes with Router amounts at the same block adds two reads during qualification and checks both directions. No separate Quoter is needed. |
| 10 | Outside this V2 exercise. | No V3 compatibility or effort conclusion. Keep this section conditional to avoid unrelated dependencies. |
| 11 | Useful precision rules. Snapshot consistency needs a concrete acceptance test. | A height can survive a reorganization while its hash changes. Pin the block and recheck its hash and expiry. Add a reorganization fixture and budget for the extra read. The [Pair update](https://github.com/QuickSwap/QuickSwap-core/blob/27a8426ac90e4f34862483d6338b5febc79d99e0/contracts/UniswapV2Pair.sol#L73-L74) also bounds both resulting balances to uint112. |
| 12 | Clear and compatible for ordinary ERC-20 transfers. | [Router02](https://github.com/QuickSwap/QuickSwap-periphery/blob/522a94168b0814d0776d834119df377f03898807/contracts/UniswapV2Router02.sol#L224-L251) enforces maximum input and minimum output. Keep floor for BUY and ceiling for SELL. Add calldata decoding assertions for path, recipient, deadline and zero native value. This avoids native-token handling. |
| 13 | Useful feasibility checklist. Fee selection and finality need network-specific evidence. | Type 2 uses gas price minus block base fee as a tip estimate. This can be stale or nonpositive. Document rejection conditions, maximum POL exposure and actual gas used times effective gas price separately. Finality, missing receipts and ambiguous logs need additional negative tests. |
| 14 | Clear configuration split. Compatible. | Only ORBS and the specified quote asset are configured. Parameterizing token order avoids duplicate pricing code. Test reversed ordering synthetically without selecting another pool. |
| 15–17 | Useful sequencing and acceptance labels. Stop conditions are ambiguous when source access fails. | Distinguish blocked deployment qualification from independent offline arithmetic and ABI tests. This retains useful work while preventing unsupported operational claims. Record outstanding evidence per contract. |
| 18 | Clear authorization boundary. | The owner has deferred evaluation. Retain this gate to avoid introducing profitability infrastructure during technical review. |
| 19–20 | Useful traceability and reference list. | Pin source revisions and link each formula and selector to its implementation. This adds documentation effort and makes later comparison possible even if repository branches advance. |
| 21 | Clear and compatible with the mission. | Keep technical results, economic results and owner approval distinct. A deterministic pool address and offline tests establish no live execution outcome. |

## Proposed optional CREATE2 check

The [published pairFor implementation](https://github.com/QuickSwap/QuickSwap-periphery/blob/522a94168b0814d0776d834119df377f03898807/contracts/libraries/UniswapV2Library.sol#L19-L35)
sorts the two addresses numerically, putting the quote token first. Hash the packed
20-byte addresses for the salt. Take the last 20 bytes of Keccak-256 over
`0xff || factory || salt || initCodeHash`. With Factory
`0x5757371414417b8C6CAad45bAeF941aBc7d3Ab32` and init-code hash
`0x96e8ac4277198ff8b6f785478aa9a39f403cb768dd02cbee326c3e7da348845f`,
the offline result was exactly `0xB2b6D423e535b57aaD06E9866803B95fB66152EA`.

This inexpensive local check detects inconsistent inputs before RPC access.
Recommend it only where the actual derivation and init-code hash are sourced.
A mismatch warrants investigation of the configured deployment. Never search
for a substitute. Retain runtime code, Router factory, Factory pair, Pair factory,
token identity and quote checks. CREATE2 cannot prove deployment, token behavior
or available liquidity.

## Measured effort

The socket-denied baseline ran 290 tests in 13.195 seconds. This measures test
runtime only. No reliable per-section engineering times were recorded. Effort
observations above describe added or avoided work.

## Agent 0 correction review, 2026-12-18 UTC

[CORR-001 evidence](DEX-POLYGON-QUICKSWAP-V2-CORR-001.md) supports these
proposals for a future draft. No standard or project policy was changed.

* §§6, 16–17. Track published source, deployed implementation, runtime
  identity and operational acceptance separately. A generic bridge proxy
  can use a custom slot. This requires extra research per token.
* §§11–12. Require unsigned serialization through the installed account
  library. Calldata assertions missed lowercase destinations and RPC-only
  sender metadata. Two hash vectors provide an inexpensive regression check.
* §13. Record fork heights for calldata floors and system events. Reverts
  can retain a Bor tip log. Require block membership and log attribution
  before settlement. Extra negative fixtures cost maintenance across forks.
* §§3, 16. Require independent wire fixtures and enabled sibling Worker
  cycles around failures. Reusing implementation selectors and testing
  only a disabled sibling left gaps despite 301 passing tests.
