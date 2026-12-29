# Deployment state — authoritative last observation, not live telemetry

Last owner observation: 2026-12-29 (owner supplied session-verification release status and shared Dry-Run preflight diagnostic). Update this record after every confirmed deployment or rollback (including separate infrastructure changes). Git HEAD is never a substitute for the live `current` pointer.

| Item | Last verified/reported value |
|---|---|
| Repository release source | Protected main (owner-approved session verification, PR #28) |
| VPS runtime slot | 101b5a355f0d1da29e5e8f9308eb6cf7a65a8cca (session verification correction; pointer and catalog active match) |
| Previous runtime slot | 1352dc8f2d1fb78acb4549bb030c06bc5e62b038 (QS07; catalog previous; retain) |
| Public proxy deployment revision | f63d4a241b1633e637665b12ff90b561197d6be7 (F10; owner VPS output PASS) |
| F10 public URL | https://bot.elvito.site — owner confirmed post-F11 login; post-QS07 and post-session-correction desktop panel observed (owner screenshots); mobile login pending |
| Security | Password + TOTP, TLS on loopback, Cloudflare origin key/firewall, no extra Access login; trial Dry-Run verified at switch |
| Runtime deployment | QS07 release gates/backup/switch/health observed PASS; session-verification candidate active confirmed from pointer/catalog (full latest activation transcript not supplied) |
| Workers | Desktop shows Dry-Run/shared, all four inactive, no boot intent. Owner confirmed metis-bot ActiveState=inactive, SubState=dead, MainPID=0, Result=success, ExecMainStatus=0, NRestarts=0; shared-balances.json exists. Start audit requested/unverified; shared preflight and approval configuration fail with FileNotFoundError before systemd execution. Later owner screenshots show active NetSwap Dry-Run and recent DEX quote events from NetSwap and QuickSwap. Live Prices empty, QuickSwap status unknown and Connections stale; full acceptance pending. No real orders authorized. |
| Maintenance | Catalog active matches pointer; previous recorded; upstream unknown; no pending/running maintenance |
| F09-B / QS07 | Full panel/worker acceptance pending; shared NetSwap/QuickSwap Dry-Run trial and read-only peer checks pending |
| TLS expiry | 2027-03-24, manual DNS-01 renewal needed before expiration |

## QS07 corrected VPS release (2026-12-29)

Owner supplied the actual successful update transcript for
`1352dc8f2d1fb78acb4549bb030c06bc5e62b038`. The reviewed release record
reported core, web, core_dependencies, web_dependencies and frontend all
pass. The owner typed ACTIVATE, the script verified trial Dry-Run (disarmed
or Dry-Run approval), verified backup and release switch, and reported
REVIEWED MAIN RELEASE ACTIVATED. Two transient curl connection errors on
port 8765 during startup resolved to health status ok, phase F08,
engine_connected false. The phase label is not the release SHA. Both runtime
aliases point to current; status confirmed matching active catalog and
previous F11. The service output labels were partially garbled; no exact
worker states, external login, successful quote cycle, simulated fill,
shared ledger migration or real trading permission are inferred.
Keep the hard trial guard and credential isolation intact. Follow
[shared QuickSwap staging](deploy/SHARED-QUICKSWAP.md) and
[QS07 trial handoff](project/evidence/quickswap/QS07_RELEASE_READINESS.md)
for owner-local configuration and Dry-Run start. No Normal activation or
real trade is authorized. Do not remove any slots until acceptance and
separate reviewed retention checks.

## Owner-approved session verification correction (2026-12-29)

Owner reported that the five-minute Verify window blocked a Start request
and supplied the desktop Workers/Security panels showing the logged-in
owner and successful verification. The owner explicitly approved removal
of the separate Verify expiry and repeated verification during a valid
authenticated session. Password + MFA login, existing idle/absolute
session expiry and all other security, financial and Dry-Run guards
remain. Subsequent owner read-only status confirms the actual active slot
`101b5a355f0d1da29e5e8f9308eb6cf7a65a8cca`, previous QS07 slot
`1352dc8f2d1fb78acb4549bb030c06bc5e62b038`, aliases intact, upstream
unknown and no pending/running maintenance. The Workers screenshot no
longer shows the old Verify-expired notice; it reports waiting for a
verified service outcome and an unverified outcome. The fixed service
show values confirm stopped state, no PID, success result, zero restarts
and exit status zero at observation. The paper allocation file exists. Subsequent owner read-only diagnostics
show empty ExecMainStartTimestamp and ExecMainExitTimestamp, and recent
Start actions audit as requested then unverified. Under root and the
metis-bot UID, Dry-Run mode, shared selection, separate QuickSwap peer stop,
paper inventory and legacy history checks passed. Shared preflight and
approval configuration raised FileNotFoundError; current plan approval was
absent or did not match. The reviewed preflight reads the saved QuickSwap
profile before approval; the other required inputs passed independent
checks, indicating the missing saved QuickSwap configuration profile.
The owner can save the already-approved 0.2 USDT profit threshold, 0.5 POL
fee cap and 5 POL reserve in Configuration > QuickSwap, without changing
the fixed market or inventing new policy. Verify Saved profile, then
perform an explicit Dry-Run Start from the panel. Actual save, startup and
market readiness have not yet been observed. No runtime redeployment or
change to security or execution guards is needed for this configuration
correction.
See [session policy](deploy/HTTPS-TRIAL.md#owner-approved-session-policy-2026-12-29).
The full shared Dry-Run acceptance remains pending.

## Shared observability correction (2026-12-29)

Owner screenshots after the configuration correction show NetSwap active in
Dry-Run, recent NetSwap and QuickSwap DEX quote events, but no displayed
prices, QuickSwap unknown status and stale connection observations. This is
observed panel behavior, not proof of actual successful transactions or an
exact new runtime SHA. The last confirmed runtime pointer remains the
session-verification release above. The observability correction separates
read-only status sampling from exclusive lifecycle mutation locks, timestamps
snapshot validation after file reads, and retains last-known quotes as
explicitly non-current display data. Cycle logs include bounded route, cycle,
stage, outcome, duration and safe failure classifications. The existing
shared KuCoin producer reports public read health independently of cache
freshness; panel refresh never initiates provider requests. No trade decision,
quote expiry, fee or authorization changes. Live VPS acceptance pending.

## Historical QS07 failed VPS test gate (2026-12-29)

Owner supplied output for candidate `8fff8fa5bd81bf4a659dc003638128205c1453f9`:
515 core tests, 15 failures, 12 errors; core gate failed, web, dependencies and
frontend gates not run. Installed worker settings/RPC paths were denied by
the existing test sandbox. The script reported `TEST GATE FAILED` before the
activation prompt; F11 was still the last verified runtime at that time.
The corrected candidate subsequently passed the unchanged VPS gate as
recorded above. Retain the failed slot until separately reviewed cleanup.
See [QS07 gate correction](project/evidence/quickswap/QS07_GATE_CORRECTION.md).

## Storage inventory (owner output)
- Filesystem: 19G total, 11G used, 8.5G available (56% used).
- Eight release slots, approximately 276–278M each. Retain active 101b5a355f0d1da29e5e8f9308eb6cf7a65a8cca and previous 1352dc8f2d1fb78acb4549bb030c06bc5e62b038.
- Other observed slot names (not yet authorized for live cleanup without acceptance and fresh safety checks):
  - 428528bd8a799138d9a364442cccda95d182a389
  - 8fff8fa5bd81bf4a659dc003638128205c1453f9 (failed candidate)
  - a56625512d3721f5b84863ca794d35df07a45827
  - b8617b8eb630084e3888a71baf66b2894f7f028a
  - e5ef9d895607b5c85e2aaff6bb13734f021d535c
  - f9d9e56d3f5325b6ce950d0479a32e060a99ec11
- /root/Bot-Arbitrage (97M), /root/Bot-Arbitrage-web-trial (3.4M), /opt/metis-bot-legacy-d660cb5 (91M). Do not remove the original Git checkout: the trial checkout may be a linked worktree. Audit and backup before any legacy path cleanup.
- Seven integrated branches were deleted after main merge. Retain feature/web-admin-dashboard temporarily until owner confirms post-QS07 panel operation and rollback plan is reviewed. No obsolete runtime directory has been deleted.
- A documentation-only record update to main does not require redeploying the runtime.

Use `deploy/status.sh` (sanitized, read-only) on the VPS when a fresh observation is needed. Compare actual pointer with catalog, and record confirmation. Never record credentials, private header keys, OTPs, wallet identifiers or private state.

## Owner CLI and independent Worker control (2026-12-29)

The owner rejected the previous flat CLI and last-50-line log view, and
explicitly approved distinct per-worker Start, Stop, Restart and
Normal/Dry-Run selections. This source revision implements the main and
four worker submenus, live cycle console and separate trading/error
streams, worker-filtered profit, per-worker generation/acknowledgement,
cooperative drain and restart, common account/price coordinator and
separate paper/real cycle scheduling for a Normal-capable host.
The existing VPS trial remains Dry-Run; no live trade or Normal activation
has been performed. The mixed-mode web financial summary remains
single-mode and protected plan/RPC configuration still requires a stopped
host. See [owner CLI](deploy/OPERATOR-CLI.md). The last observed runtime SHA
above is unchanged until the owner supplies new status output.

## Owner-observed live CLI regression (2026-12-29)

The owner supplied live NetSwap and QuickSwap Dry-Run console excerpts.
NetSwap's two DEX routes and METIS-USDT prices were observed and negative
estimated profit calculated. The new flattened console format conflicts
with the prior owner-approved METIS-LOG-FORMAT-001; this revision restores
the exact established multiline labels, ordering and precision, including
the combined report for contemporaneous route cycles. Neither route waits
for the other to evaluate or trade. Unmatched cycles are displayed as
incomplete rather than combining old price data. Tail suppresses recurring
file headers. QuickSwap had valid router DEX buy/sell prices for 10,000 ORBS
but repeatedly skipped at kucoin_price with no valid ORBS-USDT cache frame.
The excerpt alone cannot distinguish REST, metadata, depth, time, pricing
or cache rejection. No live VPS probe has been observed in this revision.
The fixed 0.004471 USDT cost is now shown in the DEX-only final price and
total even when the exchange frame is unavailable; pool fee is already
included by the router. No trade or stale price fallback is introduced.
Producer failures now retain bounded, fixed stage/reason diagnostics per
symbol/amount. An actual VPS public ORBS metadata/depth/price test remains
necessary to establish the underlying live cause. Exact active/previous
slot SHA remains unverified by the provided console excerpts; do not infer
it from main. The trial remains Dry-Run; no Normal activation or real
trade authorized.

## Owner ORBS public depth diagnostic (2026-12-29)

The owner ran the read-only public VPS probe. Metadata reported base step
1, quote step 0.00001 and price step 0.000001; depth was received with age
0.143 seconds, 100 asks and 28 bids, and passed snapshot validation.
The buy calculation then failed with the exact message
`depth violates symbol price or size increments`. That message uniquely
identifies the check applying new-order increments to observed aggregated
depth; it does not identify a particular row or distinguish price from
size. There is no evidence of a connectivity problem in that probe.

KuCoin's public [Get Symbol](https://www.kucoin.com/docs-new/rest/spot-trading/market-data/get-symbol)
defines order price/size constraints, and [Get Part OrderBook](https://www.kucoin.com/docs-new/rest/spot-trading/market-data/get-part-orderbook)
returns depth aggregated by price. Preserve exact positive observed levels
without quantizing each row or rejecting it based on the submission grid.
Existing public snapshot structure, ordering, crossed-book, timestamp,
full-volume, order-size/limit and fee checks remain. FOK limits remain
tick-aligned and within the existing slippage; rechecking depth at that
limit is mandatory. Insufficient depth at the permitted limit now has a
separate diagnostic. No increase to slippage, price freshness, or fee.
Offline regression fixtures use the observed metadata and synthetic
fractional sizes/off-tick levels (not a replay of unprovided live depth).
An exact post-update live Dry-Run result is still needed. Runtime pointer
not observed in this probe; no activation or real trading authorized.

## Owner QuickSwap console-format correction and live pricing observation (2026-12-29)

The owner reports NetSwap running correctly and supplies QuickSwap
Dry-Run console excerpts: cycle 10 failed at DEX quote with
`transport_failed`; cycles 11 and 12 obtained both DEX and KuCoin
full-volume ORBS quotes, evaluated both arbitrage directions below the
configured 0.2 USDT threshold (negative estimated and bounded profit),
and had OBSERVED outcome. This is live evidence of successful price
calculation after the previous increment correction, not proof of
uninterrupted RPC connectivity or successful trade. No exact runtime
pointer or release status was supplied, so retain the previous recorded
slot as the last verified pointer. The owner requests the five multiline
QuickSwap entries corresponding to the existing NetSwap report. Preserve
their labels and sell-first order; use the approved final DEX unit prices,
observed KuCoin unit prices, and direction-specific engine cost/proceeds/
profit. Report incomplete cycles and known execution outcomes separately;
no stale values, no altered RPC retry policy, no pricing/admission changes,
no real trading or Normal activation. Offline tests reproduce the supplied
successful cycle's exact multiline price and profit values and cover missing
cache, failed DEX, a simulated fill and Normal bounded display.
