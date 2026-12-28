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
   retry, balance and liquidity timings. The paper POL valuation must be an
   explicitly chosen hypothetical assumption, separate from a real valuation.
   Zero fee cap or profit threshold means **not configured**, not a safe default.
3. In the local owner CLI select Dry-Run. Use the Shared QuickSwap settings
   > Paper allocation to specify new hypothetical ORBS/USDC.e/POL and KuCoin
   ORBS allocations. Existing persisted NetSwap and KuCoin paper inventory,
   initial allocations and trade history are preserved. Insufficient paper
   funds block the hypothetical fill; they do not reset the shared ledger.
4. Save General > Shared NetSwap / QuickSwap service. This is opt-in and does
   not start or arm the service, and legacy mode remains unchanged until
   selection. Explicitly Start in Dry-Run. Both worker status rows represent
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

## Normal is not qualified by QS06

The offline gates and independent advisory review are recorded in
[QS06_REVIEW.md](../project/evidence/quickswap/QS06_REVIEW.md).
Actual production RPC, market depth, token/proxy behavior and account fee
policy remain unverified. Keep the installed hard Dry-Run drop-in and
credential isolation intact pending separately reviewed QS07 procedures.
No web/Telegram credentials or mode arming is supported.

Run the new public-only preflight on an authorized network-accessible
checkout: `python -B -m tools.check_qs06_public --metis-amount 50 --pol-cap 0.5`.
Use the actual configured NetSwap amount for each route. It returns public
observations only and never creates qualification or orders. Establish
independent token/proxy review and account-specific fee/debit/rounding/tax/
discount policy before locally provisioning schema 2
`/etc/metis-bot/shared-qualification.json` (root-owned, protected service
group read, no world access). Required fields: schema=2, review (immutable
review revision), account, wallet, chain, base, quote, pool, router,
token_valid_until, fee (rate, currency, observed_at, expires_at,
ceiling_rounding, tax_free, discount_accounted), pol_source
(`kucoin:POL-USDT:public-asks`) and code_hashes (five fixed contract
addresses to independently reviewed runtime keccak hashes). Timestamps
are Unix seconds; do not generate example approval flags or hashes as live
evidence. The approval hash includes this static record. Changing it
requires renewed explicit owner approval.

The actual service periodically verifies the ORBS fee rate using the same
verified account (read-only, no inferred fee currency); separately refreshes
a public POL/USDT ask-depth mark for the configured cap every 15 seconds,
with age <=15 seconds. The latter is a bounded observed cost reference
from a distinct market on the same exchange, not executed FX or exact
realized USD PnL. Missing or stale evidence denies new QuickSwap actions.
A frozen original FOK may only be sent within its original fee evidence
expiry (<=60 seconds authenticated observation); measure real finality and
review holds before Normal. There is no POL order.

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
original identities; no manual release or replay is provided. Expired market evidence may permit recovery-only startup only with the
original accounts, preserved static review and exact approval. Missing or
changed review or account requires locally reviewed manual recovery. No
automatic restart hedge or new financial admission in recovery-only mode.

Once a shared paper ledger or shared account binding exists, the normal
settings UI will not switch back to the legacy worker (which is not compatible
with this history). Any downgrade or recovery requires independently reviewed
backup/restore and journal continuity, not switching a flag or recreating a
database. A sealed incompatible release cannot be switched in after integrated
history. No VPS installation, activation, real quote qualification, trading
or rollback has been performed as part of QS05–QS06.
