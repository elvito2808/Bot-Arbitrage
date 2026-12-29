# QS05–QS06 shared execution: staged operator workflow (not deployment approval)

The existing `metis-bot.service` is the group supervisor. When explicitly
selected, it runs independent NetSwap (m.USDT and optional m.USDC) and QuickSwap
(ORBS/USDC.e, exactly 10,000 ORBS) cycles with one KuCoin Classic Spot account,
one public depth producer (15-second cadence), and a coordinator-owned global
financial admission gate. Stablecoin accounting is the owner-approved 1:1
USDC.e/m.USDT/m.USDC to USDT assumption; no conversion operation is performed.
The producer uses exact market/size/revision requests, including ORBS-USDT.
If its data are absent, mismatched or expired, each Worker skips that cycle
without waiting. Change the maximum age in General > Shared execution
(default 15 seconds). The cadence remains 15 seconds.

## Staging after separately reviewed release approval

1. Preserve existing immutable release and verified private backup. Verify
   stopped/disarmed NetSwap and stop/disable-on-boot the separate QuickSwap
   read-only peer. Stop other read-only peers before changing General defaults.
   Do not force stop a pending transaction or replace any journal.
2. In Configuration > QuickSwap (or local owner CLI > Shared QuickSwap
   settings), preserve the fixed pair and volume. Explicitly set minimum
   profit, maximum POL fee and reserve. QS06 owner-approved inputs are
   `0.2 USDT`, `0.5 POL`, and `5 POL`, respectively; save while stopped,
   not via automatic defaults. Review gas, slippage, receipt,
   retry, balance and liquidity timings. Paper gas debit is simulated at
   the configured POL cap; USD profit uses the owner-fixed 0.004471 USDT
   per attempted swap, without a POL market price.
   Zero fee cap or profit threshold means **not configured**, not a safe default.
3. In the local owner CLI select Dry-Run. In the current CLI, use
   Balances (7) > Paper allocation (2) to configure all hypothetical assets.
   New allocations default to NetSwap METIS 3000, m.USDT 5000, m.USDC 5000;
   QuickSwap ORBS 100000, USDC.e 5000, POL 20; KuCoin METIS 3000,
   USDT 15000, ORBS 100000. Existing explicitly configured amounts and
   persisted assets are preserved, not silently replaced.
   To apply these defaults to an existing shared ledger explicitly:
   stop the bot, verify stopped/no boot intent, select shared Dry-Run,
   open Balances (7) > Restore default Dry-Run inventory (3), and confirm y.
   This changes the listed current and initial paper amounts, preserves
   existing trade records and logs the reallocation in paper_reallocations.
   It does not update Normal balances or reserve settings. Use the CLI main
   Start (1) after the change; the first projected Dry-Run balance replaces
   the old snapshot, then the 30-minute schedule resumes. Ordinary
   restarts and insufficient paper funds do not reset the shared ledger.
4. Save General > Shared NetSwap / QuickSwap service. This is opt-in and does
   not start or arm the service, and legacy mode remains unchanged until
   selection. After configuration and paper allocation, use the local owner CLI `sudo metis-bot` > 2 Start in Dry-Run to bind the new approval fingerprint. After future settings changes, use the local CLI to approve the changed plan again. Both worker status rows represent
   the same group service; each route's Enabled setting remains independent.
   Panel Start/Restart is Dry-Run only. Safe Stop on either row requests a
   cooperative stop of **both** trading workers and clears group boot intent
   when no unresolved real trade remains. Unverified stop is not permission
   to force kill. MMFinance and Ubeswap remain read-only independent peers.
5. Check applied configuration revisions, independent DEX and CEX quotes,
   cache freshness, Opportunities, Balances, Trade History (filter ORBS/USDC.e),
   Telegram and connection health. A service being active is not proof of
   market readiness. Dry-Run never receives private keys, uses a signing port
   or executes real trades.

## Keep Normal disarmed during QS07

The earlier independent offline review is recorded in
[QS06_REVIEW.md](../project/evidence/quickswap/QS06_REVIEW.md); the owner's
superseding calculation decisions are in [QS06_OWNER_POLICY.md](../project/evidence/quickswap/QS06_OWNER_POLICY.md).
The owner accepts the fixed V2 pool/token addresses and fee assumptions
without a separate external qualification certificate. Both KuCoin
markets use a 0.1% USDT fee assumption; the direct V2 0.3% LP fee is
embedded in the input-side quote, not deducted twice. ORBS is exactly
10,000 for buys and sells. Each attempted swap uses 0.004471 USDT for
estimated P&L, including canonical reverted attempts. Raw actual POL
debits remain recorded and are checked against the configured native gas
cap and reserve. Normal estimated P&L is distinct from realized USD P&L.

The owner-only CLI writes a protected `shared-normal-identity.json` during
explicit stopped Normal approval, binding the actual configured KuCoin UID
and both wallet identities to the approval fingerprint. At startup, the
loaded credential identities, authenticated KuCoin account and original
pending journal identities must match. No external qualification record,
POL price feed, or authenticated fee-rate polling is required by this
owner policy. Actual execution guards (depth, freshness, balance, gas,
allowance, simulation, canonical finalized receipt evidence and exact
order reconciliation) remain mandatory. Real provider behavior and
operational permission boundaries have not been tested.

Keep the installed hard Dry-Run drop-in and credential isolation intact
throughout the QS07 trial, pending separately reviewed final VPS procedures. No web/Telegram
credentials or Normal arming is supported. Optional public-only observation
on an authorized network-accessible checkout:
`python -B -m tools.check_qs06_public --metis-amount 50`.
Use the actual configured NetSwap amount for each route. It returns quotes
and depth geometry only and never creates orders or approval.

When backup Polygon RPC is selected, the installed shared supervisor user
`metis-bot` must be able to read the protected root-owned Polygon backup
record while the independent peer retains its own access. Review a narrowly
scoped read ACL and actual UID permission check in QS07 (including after a
local atomic file replacement); otherwise use the primary slot or refuse
start. Never grant world access, entire peer credentials, or change other
groups. Also review systemd deterministic readiness failure/restart policy
before permitting Normal. No installation action is authorized here.

The original fixed NetSwap/KuCoin journals are kept, with the additional fixed
`/var/lib/metis-bot/quickswap.sqlite3`. Normal initialization adds the shared
account binding under the host fence; original pending legacy history must
be reconciled before selection. These files and their sidecars are included
in the existing private backup tree and database integrity checks. An open
unknown or incomplete trade holds the entire common account's new financial
admission; the peer remains free to observe prices. Recovery reads only
original identities; no manual release or replay is provided. Pending history
permits recovery-only startup with the original accounts and exact approval.
Missing or changed identities require locally reviewed manual recovery. No
automatic restart hedge or new financial admission in recovery-only mode.

Once a shared paper ledger or shared account binding exists, the normal
settings UI will not switch back to the legacy worker (which is not compatible
with this history). Any downgrade or recovery requires independently reviewed
backup/restore and journal continuity, not switching a flag or recreating a
database. A sealed incompatible release cannot be switched in after integrated
history. No VPS installation, activation, real quote qualification, trading
or rollback has been performed as part of QS05–QS06.
