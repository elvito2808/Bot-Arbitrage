# QS05 shared execution: staged operator workflow (not a deployment approval)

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
   profit, maximum POL fee and reserve, and review gas, slippage, receipt,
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

## Normal is not qualified by QS05

Do not arm Normal until QS06 verifies live public RPC, fixed contract/token
behaviour, ORBS account-specific fee/debit and market increments/constraints,
production risk settings and an independent fresh bounded/exact POL valuation.
The local owner must separately approve Normal; no web/Telegram credentials or
mode arming is supported. The root-owned protected qualification record is a
fail-closed boundary, not a certificate issued by this implementation.
The local CLI may initialize a **new** Polygon journal under the existing host
fence and enter a Polygon key in the existing systemd credential directory,
using the existing authenticated KuCoin UID. Never copy secrets or evidence
files to Git, chat or the web panel. Missing, stale, changed or conflicting
qualification prevents admission. A reviewed mechanism to provide/refresh
the valuation and qualification is still a QS06 operational action.

The original fixed NetSwap/KuCoin journals are kept, with the additional fixed
`/var/lib/metis-bot/quickswap.sqlite3`. Normal initialization adds the shared
account binding under the host fence; original pending legacy history must
be reconciled before selection. These files and their sidecars are included
in the existing private backup tree and database integrity checks. An open
unknown or incomplete trade holds the entire common account's new financial
admission; the peer remains free to observe prices. Recovery reads only
original identities; no manual release or replay is provided. If the
qualification or account is not usable, fail closed and seek exact recovery.

Once a shared paper ledger or shared account binding exists, the normal
settings UI will not switch back to the legacy worker (which is not compatible
with this history). Any downgrade or recovery requires independently reviewed
backup/restore and journal continuity, not switching a flag or recreating a
database. No VPS installation, activation, real quote qualification, trading
or rollback has been performed as part of QS05.
