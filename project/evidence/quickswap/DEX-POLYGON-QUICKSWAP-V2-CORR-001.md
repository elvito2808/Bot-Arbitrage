# DEX-POLYGON-QUICKSWAP-V2-CORR-001

Agent 0 review • 2026-12-18 UTC • [Draft PR 20](https://github.com/elvito2808/Bot-Arbitrage/pull/20)
on feature/polygon-quickswap-v2 from `f5ff8266b3d174402e1da181f1f3af855b228277`.

## Offline verification

Clean Git archive of the starting commit and clean index export after corrections,
Python 3.12 with repository requirements, `python -B tools/run_offline_tests.py`
under Linux seccomp. Baseline 301/301 in 13.597 s. Corrected 311/311 in
13.446 s. All original cases retained, including disabled NetSwap. Ten new
tests bring QuickSwap coverage to 21 test methods. No signing, endpoint
tests, approvals, orders or production changes.

## Findings and corrections

1. **Unsigned payload.** With eth-account 0.13.7 the lowercase Router fails
   address validation. Even with checksum, including from causes an unknown
   keyword error. client.prepare now checksums the destination and retains
   from only in RPC calls. Pass the original wallet separately to
   `finalized(rpc, tx_hash, expected, sender=wallet)`. The type-2 test feeds
   the complete result directly to TypedTransaction.from_dict and checks
   both unsigned RLP signing hashes. These hashes are synthetic fixtures,
   never transaction IDs. No keys are involved.
2. **Attribution.** receipt.finalized requires unique hash membership in the
   canonical block at the shared transaction index. All log block numbers,
   hashes, transaction identities, removal flags and unique log indexes
   must agree. Missing or inconsistent evidence raises RpcError. Tests
   cover empty, duplicated and misplaced hashes, absent and inconsistent
   log metadata, unrelated transfers and insufficient gas usage.
3. **Bor fee logs.** [Log construction](https://github.com/maticnetwork/bor/blob/e479c006fe3df826ab12d65f7b76050c31180cdb/core/bor_fee_log.go#L48-L118)
   defines the system address 0x1010, signature, four topics and five words.
   [Fee processing](https://github.com/maticnetwork/bor/blob/e479c006fe3df826ab12d65f7b76050c31180cdb/core/state_transition.go#L618-L694)
   can emit a positive tip even when execution fails.
   [EVM context](https://github.com/maticnetwork/bor/blob/e479c006fe3df826ab12d65f7b76050c31180cdb/core/evm.go#L49-L67)
   uses the [configured Rio beneficiary](https://github.com/maticnetwork/bor/blob/e479c006fe3df826ab12d65f7b76050c31180cdb/params/config.go#L442-L530)
   from block 77,414,656. Accept zero or one matching system event on
   revert. Check payer, beneficiary and tip equal to gasUsed times
   (effectiveGasPrice minus baseFeePerGas). Ignore deprecated balance
   words after structural validation. Charge the full receipt fee only
   once. Pre-Rio fee events, unexpected beneficiaries, duplicates and
   other revert logs remain unresolved. Tests cover success and failure.
4. **Gas bounds.** For these empty-access-list type-2 contract calls, count
   zero bytes once and nonzero bytes four times. Add 21,000 to four times
   the count before Prague and ten times the count from block 73,440,256.
   See [Bor floor computation](https://github.com/maticnetwork/bor/blob/e479c006fe3df826ab12d65f7b76050c31180cdb/core/state_transition.go#L134-L147)
   and [enforcement](https://github.com/maticnetwork/bor/blob/e479c006fe3df826ab12d65f7b76050c31180cdb/core/state_transition.go#L509-L531).
   Reject estimates outside the floor and pinned block gas limit. Test
   both sides of activation, 21,000, 24,000 and over-limit estimates.
   No multiplier. The floor alone cannot prove execution.
5. **Deployment evidence remains incomplete.** Documentary follow-up below.
6. **Independent tests.** Fixed ABI selectors and return types replace
   mock generation from client.ABI. Receipt encoding uses independent
   wire types. Malformed block and ABI responses fail closed. An enabled
   MetisWorker completes two distinct mock quote cycles across a QuickSwap
   transport exception with one connection. No production scheduler tested.

## Contract research update

The [Polygon mainnet archive](https://github.com/tintinweb/smart-contract-sanctuary-polygon/tree/5e5bbae191cb03ae7ea58c80219e44edfb938a1d/contracts/mainnet)
contained no source filenames matching the five exact addresses. A Mumbai
Router match was excluded. The proxy denied HTTP CONNECT with 403 on all
five Sourcify v2 contract metadata requests for chain 137. Archive absence
does not imply an unverified contract on the explorer.

Polygon's published [upgradeable child ERC-20](https://github.com/maticnetwork/pos-portal/blob/d17f6d8a8f61d0b3f67b4e7ad05aa0e2841ee6f2/contracts/child/ChildToken/UpgradeableChildERC20/ERC20.sol#L174-L238)
subtracts allowance and transfers equal amounts in the reference implementation.
The [proxy](https://github.com/maticnetwork/pos-portal/blob/d17f6d8a8f61d0b3f67b4e7ad05aa0e2841ee6f2/contracts/common/Proxy/UpgradableProxy.sol#L9-L78)
uses a custom implementation slot and supports upgrades. Neither source
establishes that ORBS or USDC.e uses that code. Keep all five deployed
source/ABI matches, proxy resolution at a recorded block, token restrictions,
taxes and rebasing open. Do not infer identity from token lists or CREATE2.
See [original evidence](DEX-POLYGON-QUICKSWAP-V2-001.md) for addresses.
Await Agent 0 review and owner clearance before operational checks.
