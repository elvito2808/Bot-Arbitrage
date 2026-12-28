# QS06 — owner decision closure (2026-12-29)

**Offline implementation and verification: PASS. Ready for owner review
and QS07 Dry-Run authorization. Not deployed; Normal is not armed.**

Agent 0 continues QS-REQ-02/QS-PLAN-02 under Agent-Management-Framework
2.0.0 (immutable framework revision 95ea56940489ec864d22cab23ad7149e38e6ad5a).
Parent QS06 commit f6e2aa26107ba1d7239131409ed2d36c4becaef8, tree
99e81251326565b6e3be1d19a6ba98d9b621d7ed. Protected main checked as
7189a5aeaceb1ab08bc3652af2965513378db634. The earlier independent advisory
review in QS06_REVIEW.md is historical: its external fee/contract/valuation
certificate requirements are superseded by the owner's explicit decisions below.
This bounded correction and regression verification are by Agent 0.

## Owner-approved policy

| Item | Policy |
| --- | --- |
| Polygon QuickSwap V2 LP | 0xB2b6D423e535b57aaD06E9866803B95fB66152EA |
| ORBS | 0x614389EaAE0A6821DC49062D56BDA3d9d45Fa2ff |
| USDC.e | 0x2791Bca1f2de4661ED88A30C99A7a9449Aa84174 |
| Volume | Exactly 10,000 ORBS bought or sold |
| Pool fee | 0.3% of input: ORBS for sell, USDC.e for buy |
| Stable valuation | 1:1, no FX lookup or conversion |
| QuickSwap network estimate | 0.004471 USDT per attempted swap |
| KuCoin | Shared Classic Spot account; 0.1% of USDT notional, USDT fee assumption for both markets |
| Native transaction ceiling and reserve | 0.5 POL per transaction, 5 POL protected |
| Minimum arbitrage profit | 0.2 USDT for QuickSwap (strict existing threshold policy) |
| Finality and completion | Preserve NetSwap's canonical finalized success before opposite CEX FOK, durable original identities, retry only on confirmed failure |
| Price producer | Independent shared market depth refresh every 15 seconds; configurable age default 15 seconds; skip expired/missing prices |

The owner accepts the addresses, fee and token behavior without an external
qualification certificate. Owner screenshots of the direct V2 route show
10,000 ORBS sell: 56.524019 USDC.e estimated output, 30 ORBS LP fee;
10,000 ORBS buy: 56.907525 USDC.e estimated input, approximately 0.171
USDC.e LP fee. They are historical UI observations, not live executable
quotes. The V2 997/1000 exact-input / exact-output reserve math already
includes the pool fee and impact; no separate LP fee subtraction or
additional token debit. Network cost remains an owner assumption; the
actual native gas amount is distinct from the estimated USDT cost.

For buy DEX / sell CEX, bounded estimated profit is CEX sell proceeds
less its USDT fee, DEX maximum USDC.e debit and 0.004471 USDT.
For sell DEX / buy CEX, bounded estimated profit is DEX minimum USDC.e
proceeds less CEX maximum quote debit including its USDT fee and
0.004471 USDT. Preserve fee rounding, liquidity/slippage bounds and
all admission controls. A second swap attempt must still exceed threshold
after subtracting the first confirmed reverted attempt's fixed cost.
Two confirmed failed swap attempts yield estimated cost 0.008942 USDT.
Neither fixed network cost nor fees constitute a guarantee of actual
market conditions, actual gas or resulting profit.

## Changed execution and display

- Managed Normal and Dry-Run use the fixed owner assumptions. No separate
  POL-USDT producer or authenticated ORBS fee-rate polling, no external
  token behavior/code hash certificate, no required paper POL valuation
  setting. Prior saved configuration shape is upgraded on read without
  discarding other settings. Legacy claims with explicit valuations remain
  recoverable via their original proof.
- POL cap, reserve, balance, chain, allowances, nonce, simulation, limits,
  timing, receipt identity and exact token deltas remain enforced.
  Finality requires canonical finalized blockchain evidence, with the
  same DEX-first/failure/recovery policy as NetSwap. A frozen CEX FOK has
  no artificial expiry from a fee certificate; it still obeys the original
  price/size, account binding, funds, authorization and durable identity.
  No automatic hedge after process restart or new admission while unresolved.
- In Dry-Run the configured POL cap is a conservative hypothetical native
  debit, not an actual gas cost. The estimated USDT expense is fixed.
- In Normal actual spent POL and verified actual exchange fees/fills are
  durably recorded. Fixed-cost estimated P&L is distinct from exact realized
  USD P&L and shown separately in the trade history/details/CSV; not added
  to the realized-only totals. A fixed assumption is not exact USD valuation.
- Explicit local stopped Normal approval binds the root-owned protected
  record with both wallet IDs and KuCoin UID to the approved plan. Loaded
  credential identity, authenticated account and pending original resources
  must match. Existing approval is invalidated by the policy revision.
  Pending startup is recovery-only; changed identities fail closed.
- Existing saved cap/threshold settings are not silently changed. Apply the
  approved cap, reserve and profit threshold through the stopped-only
  owner settings during trial preparation; no existing live profile was
  accessed or edited.

## Offline verification

| Gate | Result |
| --- | --- |
| Core isolated runner | 515/515 PASS |
| Web isolated runner | 44/44 PASS |
| Both Python dependency checks | PASS |
| TypeScript/Vite frontend build | PASS |
| Git whitespace validation | PASS |

559 tests total; 4 additional core tests over the preceding QS06 gate.
Synthetic regressions cover fixed buy/sell cost and exact size, fee
currency and rate, FOK after stale public cache following finalized swap,
two confirmed failures and retry denial after prior cost, separate estimated
history projection, and managed Normal admission with no external fee/mark
and original identity/pending gates. All executed on the isolated checkout;
no real credentials, authenticated exchange operations, real signatures or
transactions. The initial focused test observed a test-only Leg attribute
typo, corrected to bounded_cost before final supported runner gates.

## Remaining gate

QS07: separately authorized Dry-Run release, actual public markets/quotes,
cache age, independent cycles, shared paper ledger, dashboard, notifications,
safe stop/reboot/backup and compatible rollback on the VPS. For the final
Normal gate review protected permission/credential isolation, RPC access
and deterministic restart, verify actual funds and preflight checks, and
obtain explicit owner activation. No requirement to independently prove the
owner-provided fee or token assumptions. No merge to main, VPS action,
live account access or Normal approval in this correction.
