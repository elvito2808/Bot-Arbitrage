# F05 financial projections

The authenticated dashboard reads four fixed operations through the existing
Unix broker. The web process has no direct journal or trading credential
access, no SQL or path parameter, and no new mutation.
 
| GET | Source |
|---|---|
| /api/v1/finance/live | Current NetSwap decision and balance projection, gated by invocation, applied configuration, mode, state, expiry and lifecycle revision |
| /api/v1/finance/balances?mode=&page= | Last 24 observed frames per mode, four per page, plus separately labelled persisted paper inventory |
| /api/v1/finance/summary?mode= | Recorded terminal P&L, known/unknown count, UTC daily and cumulative totals, unresolved count and undated terminal count |
| /api/v1/finance/trades?mode=&route=&state=&before=&since=&until= | Actual managed ledger records, cursor pagination (up to six per response), optional UTC start-date filters |

All monetary values are exact decimal strings; null means unavailable.
Trade pages are bounded by the existing IPC packet cap; summaries are limited to
50,000 rows and fail unavailable, never silently truncate. CSV includes filters,
record details and action data, at most 500 records with an explicit truncation
notice; no partial download after error. Mode is mandatory except current
observations. No token/USD conversion or independent price validation.

Dry-Run: paper SQLite inventory and recorded hypothetical fills; gross spread
is the engine's existing 1:1 estimate, with existing costs and result; no orders.
Normal: same wallet and KuCoin balance reads already performed by the engine,
including exchange-held amounts, and actual preflight signed cash floors and
admission decisions. A qualifying observation is not a fill. Separate Normal
gross spread/costs are null if not available from previews. Only NetSwap has an
integrated arbitrage engine; peers remain read-only DEX prices (F04).
Wallet internal reservations are not exchange holds, no independent per-route
allocation exists in the engine, and the maximum enabled METIS reserve is
shown for the shared wallet. No aggregate USD value or transfers.

The managed paths are /var/lib/metis-bot/paper.sqlite3 and
/var/lib/metis-bot/kucoin.sqlite3. Normal's root-owned journal manifest must
match standard installed paths. Checks include ownership, permissions,
symlinks, fixed physical tables, read-only SQLite URI, query-only mode, trusted
schema disabled, bounded read transaction and statement budget. No raw proofs,
intents, account resource identifiers or arbitrary journal paths are returned.
Legacy custom-path journals remain CLI-only.

New Normal trades record start and terminal timestamps in a small separate
arb_dashboard_times table in the existing journal transaction. Existing
records are not rewritten; undated legacy terminal records contribute only to
known cumulative P&L, and are excluded from date filters. Unknown P&L is
never replaced with zero. DEX cash normalized by separate valuation is not
presented as native stable cash; prices unavailable from actual cash/fee
evidence are null. Transaction hashes are durable intents (not confirmation);
order IDs are reconciled journal data. A failed or unresolved record is never
converted into a successful fill.

F09 must validate the installed paths/permissions, actual observations and
history on Ubuntu/systemd; F05's evidence is offline and loopback-only.
