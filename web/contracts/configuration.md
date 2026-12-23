# F03 — Configuration API and runtime contract

## Five scopes and sources

| Scope | Source of truth | Effective settings |
|---|---|---|
| general | /etc/bot-dashboard-workers/general.json (or original defaults) | Shared read-only worker interval, retry, read budget, validity, RPC timeout, IPv4, log level |
| metis_netswap | /etc/metis-bot/service.json | Both existing routes; shared execution/timing/risk controls and KuCoin settings |
| cronos_mmfinance_v2 | /etc/bot-dashboard-workers/cronos_mmfinance_v2.json | Own pair, token labels/decimals, amount, enabled, optional overrides of each general default |
| polygon_quickswap_v2 | /etc/bot-dashboard-workers/polygon_quickswap_v2.json | Same profile shape; instance-level Pair now actually consumed by QuickSwap |
| celo_ubeswap_v2 | /etc/bot-dashboard-workers/celo_ubeswap_v2.json | Own pair, labels, amount, enabled, optional overrides; decimals read from chain |

NetSwap mode and second-leg retry policy visible but fixed. Other ordinary
settings are saved using the real managed parser, including reserve, allowance,
log level and supported KuCoin controls. KuCoin fees are still governed by the
existing engine's exchange-derived policy. NetSwap shared settings apply to both
routes; only enabled/amount/threshold and presence of m.USDC differ per route.
Peer amount input is an exact decimal string in base-token units; for MMFinance
and QuickSwap it becomes bounded uint112 atomic units without float rounding.
Peer definitions and defaults do not change unless explicitly saved; null
override inherits only the named general field, not other peer state. Fixed
deployment identity and runtime chain/Router/Factory/CREATE2/decimal/expiry
checks are not loosened, and no new token valuation/ownership check is added.

## API

All endpoints require the authenticated owner; mutations require exact Origin,
JSON, CSRF, fixed schema, and an audit record before dispatch. The web process
does not read/write the trading filesystem or send systemctl. These operations
reuse the root-owned, UID-checked, bounded Unix broker from F02.

- GET /api/v1/configuration/{scope}?page=0 returns current values, resolved
  next-start values (including inherited defaults), source, revision token,
  distinct content-addressed saved version and resolved effective version,
  stopped-only writable flag, pinned adapter identity from code (read-only; default pair is not necessarily the actual deployment manifest), and 20 archived entries per page.
- GET /api/v1/configuration/{scope}/versions/{version} returns the selected
  validated public archive for comparison against the same current revision.
- POST /api/v1/configuration/{scope}/save: {"expected":"<revision>","values":{...}}
  exact full typed schema; no extra fields.
- POST /api/v1/configuration/{scope}/backup: {"expected":"<revision>"} archives
  the saved version even while active; never changes the running config.
- POST /api/v1/configuration/{scope}/restore:
  {"expected":"<revision>","version":"<archived content SHA-256>"}.
  Restore follows the same validation, locking and stopped checks as save.
  It cannot switch mode (including via a historical archive).

200 verified observation/postcondition; 409 stale/busy/unsafe state;
422 invalid value/unknown archive; 503 unavailable/unverified. No automatic
retry. Reload/read current settings before any further mutation after an
ambiguous result. No paths, env variables, unit commands, account profiles,
passwords, key material or arbitrary URLs can enter this schema. Audit stores
only fixed scope, action and result, never values.

## Safety, versioning and deployment

- All edits to a scope require affected unit(s) stopped or failed, no live
  MainPID and reboot intent cleared. General requires all three peers stopped;
  NetSwap controls are independent. Shared F02 lifecycle locks serialize
  configuration and service operations; NetSwap additionally uses its existing
  service ownership and journal transition gates. Configuration is never a
  mode approval, service start, stop, automatic restart or reboot action.
- Lifecycle status revision now also binds the configured/effective revision.
  Stale Start from before a configuration save is denied. Configured market
  labels follow the saved profile; if unavailable the catalog value is labeled.
- Each previous validated non-secret profile is durably archived first under
  /var/lib/bot-dashboard-config/<scope>/<content SHA>.json (0600, root-owned
  0700 directories). Profiles are content-addressed (identical values dedupe),
  archives validated on read and digest checked, 20 per page, maximum 1000
  distinct archived contents per scope; fail closed at cap, no automatic
  removal of old versions. A manual backup archives the saved version, not
  unsaved changes. This is config backup, not full server/ledger backup (F07).
- Actual config replacement is one same-directory temp write, fsync, atomic
  rename, fsync directory, then reread/validate. Preserve NetSwap installed
  group & mode; peer files are root-owned 0644 and non-secret by construction.
  Root-owned directories and regular single-link files required, no symlinks.
  A crash/error before replacement leaves the current configuration; after
  replacement without verified completion outcome is uncertain; backups are
  durable. No automated rollback on ambiguous commit. Invalid/corrupted
  externally edited files or archives fail closed; repair from local trusted
  operator path. Archives contain normalized effective public NetSwap settings,
  not byte-for-byte copies of legacy formatting or ignored fields.
- Resolved version describes the next explicit start, not a live runtime
  acknowledgement. Peer snapshots now contain configuration_version of
  the actual effective profile consumed on that invocation for F04. Live
  NetSwap applied version observation remains unavailable; F04 connects live
  observations and logs. A missing/config-invalid service is not claimed ready.
- F09 must install the root-owned directories from
  deploy/bot-dashboard-config.conf.example, and both updated root broker and
  peer runtime code. The templates remain uninstalled; DASHBOARD_CONTROL=0
  default. Do not expose dashboard publicly until F08/F09 acceptance.

## Reconciliation of F00 register and later panels

| F00 area | F03 disposition, source and behavior |
|---|---|
| Managed NetSwap Settings (all existing keys) | editable stopped except mode and forced zero recovery retries (Worker control/local CLI); both route presence, amount, enabled and threshold represented; parser authoritative |
| NetSwap reserve, allowance_cap, log_level | now accepted by service.json and consumed by execution/mission controls and logging; no allowance bypass |
| NetSwap chain ID, scales, Router, Factory, tokens, pair, gas oracle, Shanghai block, deployment manifest and runtime pins | fixed/pinned by dex/netswap/config.py; deployment manifest remains local protected workflow; no raw manifest path in form |
| MMFinance, QuickSwap, Ubeswap pair addresses, labels, amounts and configured decimals | editable stopped; exact typed Pair built at startup; Ubeswap decimals observed, not invented; chain IDs, Router, Factory, init hashes, forks, native identity and on-chain fee/reward/runtime hashes fixed/observed |
| Peer scheduler interval/retry/read budget, RPC timeout/IPv4, validity, enabled, log level | implemented general defaults plus profile overrides; disabled peer publishes disabled/no quote; independent clients consume settings on start |
| Peer deadline and slippage for unsigned one-shot preparation | not operative in read-only daemon; fixed diagnostic code, no order call or editable misleading trade control |
| RPC endpoint values, local TOML, Cronos env, NetSwap request timeout/IPv4 | current endpoint selection and local overrides remain protected; arbitrary web destination intentionally absent (connection/security boundary F04/F08); NetSwap RPC transport defaults remain 5s/IPv4 for managed client, not promoted to fake controls |
| KuCoin freshness, slippage, receipt timeout, request timeout, IPv4 | new managed nested service.json kucoin object, applied to market and REST client; shared balance interval from NetSwap |
| KuCoin fee policy, API/WS host, symbol, topic, fee/precision limits and standalone polling interval | fixed/observed existing market policy; standalone interval unused by managed NetSwap, no fake setting |
| Account/Telegram profiles, key/passphrase/UID, wallet, owner IDs, endpoint credentials | never read for config response, never returned/archived. Local credential replacement workflows remain; future Connections/Notifications/Security panels F04/F06/F08 only after privilege and secret-policy review |
| Paper balances, trade journals, real balances | paper initial balances local CLI for now; Balances/Trade History F05. Journals and recovery markers protected, no reset, reassignment, secret export or trade authorization |
| Legacy standalone CLI/env flags, simulation reports, raw paths, shutdown timeout | outside managed web runtime; fixed/local diagnostic controls (no arbitrary paths) |
| systemd unit identities, sandbox, restart/stop timeout, permissions, reboot markers | protected, F02 verified controls; F09 deployment acceptance |
| Log rotation/retention, Telegram event limits and confirmations | fixed currently, F04 logs and F06 system/notification settings, critical events not suppressible in F03 |
| UI bind/auth/security settings, stream cadence, monitoring, notification and update/backup policy | existing protected foundation or future F04/F06/F07/F08; UI shows limitations, no invented controls |
| CEX or Normal for three peers | absent, not created or authorized in F03 |
