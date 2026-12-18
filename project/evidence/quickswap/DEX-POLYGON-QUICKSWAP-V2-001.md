# DEX-POLYGON-QUICKSWAP-V2-001

Agent 0 review • 2026-12-18 UTC • feature/polygon-quickswap-v2 from
`ee3c751d2bc27ccd3efb953c649233394765bb0b` (both remote heads at start).

## CORR-002 • Owner price check • 2026-12-18 UTC

[Owner priority](https://github.com/elvito2808/Bot-Arbitrage/pull/20#pullrequestreview-6419523897)
supersedes the previous VPS procedure for this phase. With the feature branch
checked out, project requirements installed and the VPS clock synchronized,
run from the project root in the project Python environment.

```bash
python3 -m tools.check_quickswap
```

This one-shot command uses the configured HTTPS Polygon endpoint without a
wallet. It reads chain ID, blocks, code and contract views only. Exit 0 prints
block number and hash, code and relationship checks, reserves, both 10,000 ORBS
totals and average prices in bridged USDC.e, Unix quote time and expiry.
It includes the pool fee and excludes POL gas. Exit 1 means no usable quote.
Check the error, RPC availability and clock before repeating. Preserve output
for review. Do not proceed to transaction checks under this mission.

Following [the mandatory standard](DEX%20DEVELOPMENT%20STANDARD.md) §§5–9,
11 and 14–17, the client uses the shared read-only provider and NetSwap's
Web3 contract encoding and canonical codec checks with independent JSON.
The four files contain selected entries compiled offline with solc 0.6.12
from QuickSwap [Core](https://github.com/QuickSwap/QuickSwap-core/tree/27a8426ac90e4f34862483d6338b5febc79d99e0/contracts/interfaces)
(IUniswapV2Pair and IUniswapV2Factory) and
[Periphery](https://github.com/QuickSwap/QuickSwap-periphery/tree/522a94168b0814d0776d834119df377f03898807/contracts/interfaces)
(IERC20 and IUniswapV2Router02 inheriting Router01). These are reference
interfaces. No deployed ABI or bytecode match is claimed.

Direct integer prices must agree with both Router paths at the same pinned
block. Tests used a mock HTTP adapter with reordered JSON-RPC batches,
independent selectors and the synthetic vector below. Wrong chain, missing
code, wrong pair, inadequate reserves, stale or reorganized block, RPC error
or either Router mismatch suppresses both totals. Clean socket-denied
regression passed 311/311 before and 313/313 after. No live RPC was used.

Open findings from Agent 0 remain outside this price-only change.
QSV2-R01 requires selected Pair Swap event evidence before settlement
acceptance. QSV2-R02 requires deployment, proxy and transfer verification.
A successful price read proves neither execution nor settlement.

## Earlier correction notice

[CORR-001](DEX-POLYGON-QUICKSWAP-V2-CORR-001.md) supersedes the initial
transaction boundary, gas and receipt checks. The unsigned payload now
omits from. Retain the original sender separately. Owner VPS steps below
remain deferred pending Agent 0 review and owner clearance.

## Status and scope

Read-only technical implementation for polygon_quickswap_v2. Deployment
qualification remains blocked. No signing, approval, broadcast, production
registration, KuCoin, inventory or service changes. Phases 6 and 7 deferred.
See [standard evaluation](STANDARD.md) for recommendations and evidence.

### Polygon and token evidence, 2026-12-18 UTC

* [Polygon Bor configuration](https://github.com/maticnetwork/bor/blob/e479c006fe3df826ab12d65f7b76050c31180cdb/params/config.go#L442-L456) identifies chain 137 and London activation at block 23,850,000. [PIP-06](https://github.com/0xPolygon/Polygon-Improvement-Proposals/blob/82764b3d4ed4e9a71e226f93b88a6f3aad9f7e22/PIPs/PIP-06.md#L14) confirms mainnet EIP-1559. The [Bor transaction pool](https://github.com/maticnetwork/bor/blob/e479c006fe3df826ab12d65f7b76050c31180cdb/core/txpool/legacypool/legacypool.go#L729-L732) accepts legacy and dynamic fee types. Its [Ethereum RPC implementation](https://github.com/maticnetwork/bor/blob/e479c006fe3df826ab12d65f7b76050c31180cdb/internal/ethapi/api.go) exposes chain ID, block, code, EVM call, gas estimate, priority fee, balance and nonce reads compatible with Web3.py JSON-RPC.
* [Chain registry](https://github.com/ethereum-lists/chains/blob/9208aeeacc41ec990b8f156434000c4f1ddd95e6/_data/chains/eip155-137.json) lists POL, 18 decimals and https://polygon-bor-rpc.publicnode.com for Polygon mainnet. Provider availability, method support and fee adequacy remain untested.
* [Orbs official deployments](https://github.com/orbs-network/orbs-token/blob/7290dcaec2bf53fddbb6759209d61a8631d23725/README.md#L14-L17) identify Polygon ERC-20 ORBS. [QuickSwap's Polygon token list](https://github.com/QuickSwap/quickswap-default-token-list/blob/ac881e628fdac779fb3db022fc3db9a8a2033aa8/src/tokens/mainnet.json#L26-L32) identifies 0x2791Bca1f2de4661ED88A30C99A7a9449Aa84174 as bridged USDC.e (6 decimals), distinct from native USDC. [ORBS entry](https://github.com/QuickSwap/quickswap-default-token-list/blob/ac881e628fdac779fb3db022fc3db9a8a2033aa8/src/tokens/mainnet.json#L182-L189) identifies 0x614389EaAE0A6821DC49062D56BDA3d9d45Fa2ff (18 decimals). Treat these as expected metadata. A list symbol can differ from on-chain symbol().
* These records do not establish implementation identity. Check the [ORBS](https://polygonscan.com/address/0x614389EaAE0A6821DC49062D56BDA3d9d45Fa2ff#code) and [USDC.e](https://polygonscan.com/address/0x2791Bca1f2de4661ED88A30C99A7a9449Aa84174#code) verified sources and any active proxy implementations before acceptance. Confirm ERC-20 ABI, transfer and allowance semantics, absence of transfer taxes and rebasing, pause or account restrictions and upgrade controls. A generic bridge contract or Ethereum source alone cannot establish these properties on Polygon.

## Contract and ABI evidence reviewed 2026-12-18 UTC

* QuickSwap V2 documentation identifies the Polygon [Router02](https://github.com/QuickSwap/QuickSwap-docs/blob/9a032ba43e9da03f703f5a284e1766591669dd0c/versioned_docs/version-V2/reference/smart-contracts/v2/06-router02.md) at `0xa5E0829CaCEd8fFDD4De3c43696c57F7D7A678ff` and [Factory](https://github.com/QuickSwap/QuickSwap-docs/blob/9a032ba43e9da03f703f5a284e1766591669dd0c/versioned_docs/version-V2/reference/smart-contracts/v2/01-factory.md) at `0x5757371414417b8C6CAad45bAeF941aBc7d3Ab32`.
* [Periphery interfaces](https://github.com/QuickSwap/QuickSwap-periphery/tree/522a94168b0814d0776d834119df377f03898807/contracts/interfaces) supply IERC20 decimals, balanceOf, allowance and Transfer, and IUniswapV2Router01 factory, getAmountsIn/Out and both ERC-20 swaps inherited by Router02. [Core interfaces](https://github.com/QuickSwap/QuickSwap-core/tree/27a8426ac90e4f34862483d6338b5febc79d99e0/contracts/interfaces) supply Factory getPair and Pair factory/token0/token1/getReserves. The client stores only required input/output types.
* CREATE2 using the published Router library reproduces `0xB2b6D423e535b57aaD06E9866803B95fB66152EA` with USDC.e first and ORBS second. See [derivation and source links](STANDARD.md). No other pool was considered. Startup is lazy. Every quote checks the chain, code presence at all five addresses, deployment relationships and decimals, pins reads by block and rechecks the hash.
* PolygonScan requests for all five addresses and a Sourcify pair metadata request were denied by the network proxy (403). Upstream source and interface verification is complete for the V2 methods used. Deployed source and ABI matching for **all five** remain open. No runtime hashes are pinned. Halt qualification pending those checks. Ordinary ERC-20 transfer behavior is a diagnostic assumption only.

## Pricing and transaction decisions

Published Core enforces constant product with 3/1000 charged on input.
No Quoter, wrap or native swap leg. One reserve snapshot yields both totals
in USDC.e atoms, including price impact and pool fee. BUY adds one even
on exact division. SELL truncates. Both resulting reserves must fit uint112.
The client requires agreement with both direct Router paths. No cached fallback.

For reserves of 1,000,000 ORBS and 123,456 USDC.e, the fixed 10,000 ORBS
produced BUY 1,250,782,651 and SELL 1,218,705,822 quote atoms. Independent
socket-denied checks used quickswap-sdk 3.0.43 Pair.getInputAmount/getOutputAmount
and the published Router02 above compiled with solc 0.6.12 (optimizer 200),
executing getAmountIn/getAmountOut locally via @ethereumjs/vm 8 runCode.
Both agreed. No new project dependencies. The fixtures preserve this vector.

Independent diagnostic choices, pending owner calibration

* Use the draft's 10 s validity, 30 s deadline and 1 bp slippage defaults. Reject stale or future block times. BUY uses swapTokensForExactTokens (0x8803dbee), maximum rounded down. SELL uses swapExactTokensForTokens (0x38ed1739), minimum rounded up. Both use a two-address path, wallet recipient and zero POL value.
* Require token balance and Router allowance for maximum spend, equal pending and snapshot nonce, matching eth_call and positive gas estimate. No nonce reservation. Type 2 only. The shared read allowlist lacks eth_maxPriorityFeePerGas. Estimate tip as eth_gasPrice minus snapshot base fee, reject nonpositive values and set cap to twice base plus tip. Require POL covering gas estimate times cap. No execution margin or inclusion guarantee. Block-specific estimates and tip adequacy need owner checks.
* receipt.finalized(rpc, tx_hash, expected, sender=wallet) needs the original unsigned dictionary and a separately known hash. Check canonical inclusion at or below finalized height, transaction identity, status, resource usage and exact wallet/pair Transfer events. Actual POL fee in wei is gasUsed times effectiveGasPrice. Pending returns None. Errors or ambiguous evidence, including unexpected revert logs, remain unresolved. No automatic retry.

## Historical VPS procedure (superseded for CORR-002)

1. Use a clean isolated checkout and project dependencies. Run `python3 -B tools/run_offline_tests.py`. Check UTC clock synchronization. Keep production services and account files separate.
2. Before acceptance, obtain verified source and ABI at each listed PolygonScan address, including proxy implementations. Compare deployed code and routing, transfer restrictions and fee logic with the evidence above. Record verification block, source links, implementation addresses and code hashes. Stop on mismatch.
3. For owner-operated read checks only, use the following from the repository root. No keys are needed. Record block, hash, timestamps and atomic totals. A successful quote requires both Router comparisons. Check provider support for pinned state, batch reads and finalized blocks.

```python
from dex.quickswap.client import QuickSwap
worker = QuickSwap()
print(worker.quote())
```

4. With an existing public wallet address and pre-existing balances and allowances, call `worker.prepare("BUY", wallet)` and separately `worker.prepare("SELL", wallet)`. Inspect chain, nonce, calldata, deadline, gas and fees locally. Missing funds or permission blocks feasibility. Do not approve, sign or broadcast. Redact wallet and endpoint details from reports.
5. Return results and any errors to Agent 0. Actual execution, finality and receipt behavior require separate owner authorization and evidence. No profitability trial or integration until accepted.

## Regression record

Using Python 3.12 with requirements installed in an isolated environment,
`python -B tools/run_offline_tests.py` under Linux seccomp passed 290 tests
in 13.195 s on the clean starting branch and 301 in 13.661 s on a clean
index export. All 11 new tests passed. Initial environment lacked rlp and
subprocesses ignored PYTHONPATH with -E, resolved using a virtual environment.
An intermediate run in the original checkout passed 300/301 because
test_removal_001 found a pre-existing ignored dex/saucerswap bytecode cache.
Preserved that directory. Use a clean checkout for reproducibility.
No tests were altered or excluded. Existing NetSwap tests and dependency
checks passed in the clean run. Scheduling and live isolation were not tested.
