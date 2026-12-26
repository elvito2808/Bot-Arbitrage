# F04: live telemetry, log events and provider connections

All observations are best-effort projections of actual engine activity. The web
process still cannot read private worker files, credentials, journals or invoke
systemctl. No pricing or order admission logic depends on publication. Four
fixed IDs; authenticated same-origin GETs, CSRF and audit for POSTs.

- NetSwap publishes exact existing reserve-derived quotes for enabled routes and
  existing exact-volume KuCoin gross depth quotes (when available). NetSwap
  does **not** assert Router comparison: its engine uses a reserve formula.
  Peer DEX values come from the existing independently validated Router-match
  snapshots. Neither token parity, external price accuracy, nor address identity
  is reverified by the panel. KuCoin depth is only available from NetSwap's
  existing engine; peers remain DEX-only/read-only.
- Quotes are gated on active systemd invocation, applied effective configuration,
  valid timestamps, current lifecycle revision and expiry. Observation age,
  exact decimal values, pool fee, block/hash and reserves are shown. Browser
  removes expired values even before next poll. Deviation from reserve spot
  (buy/sell, includes pool fee, six decimal places) is a display-only ratio of
  existing observations, not a secondary quote or execution input. Network
  fees and separate RPC/compute time are not reported; duration is total
  measured observation/quote-cycle time. No fees invented for KuCoin.
- Logs are allowlisted structured events only, not raw journal or exception
  strings. Each worker retains 160 events across invocations, with four
  40-event pages. Polls every three seconds after the previous poll completes;
  browser deduplicates retained IDs, supports filters, search, time range,
  pause/resume, follow newest and filtered CSV. Rolling history may evict events
  during disconnection; no promise of complete audit or trading journal.
- RPC and KuCoin health are actual engine-read/quote-cycle observations;
  Telegram reflects actual companion long-poll outcome with current invocation
  and duration (not network RTT). Missing or >60-second health is unknown/stale.
  Managed Normal's existing Spot/account-read startup verification can be
  shown for the matching invocation; no separate private identity probe.
  Rate-limit indication only on recognized fixed transport outcomes, not
  inferred quota remaining.
- Explicit public test launches a fixed, short-lived, separate systemd probe
  unit (RPC chain ID/latest block; NetSwap additionally KuCoin public time).
  Results show test source, measured total duration, outcome and age; a completed
  test can have failed reads. No Telegram messages or orders sent. Rate
  limited per worker (30 seconds, unit start limits even on failed process);
  ambiguous outcome not automatically retried. Automatic polling is local
  snapshot reads only, never provider tests.
- Primary is the existing endpoint policy; optional backup is a locally
  provisioned HTTPS URL. Web can select only primary/backup, never supply or
  read URLs. Selection requires stopped, boot-disabled worker and matching
  revisions; NetSwap also requires journal guard. No auto failover, no restart,
  no new signing or order permission. The service consumes selected endpoint
  on next start; no silent switching during execution.

## F09 acceptance / provisioning (not installed by this change)

Install the two `bot-rpc-probe@*.service.example` templates (the NetSwap
instance is a separate literal unit). Create dedicated non-login UID
`bot-rpc-<worker>` for each, group matching worker group (NetSwap uses
`metis-bot`), so probe code reads only root-approved RPC config (not
trading state/credentials); systemd owns private probe state directories.
Provision `/etc/bot-dashboard-workers` root-owned not group/world writable.
Optionally provision per-worker `<worker>.rpc-backup.json`, root-owned,
group matching worker and mode 0640, exact JSON `{"url":"https://..."}`.
Selector `<worker>.rpc-slot.json` is root-owned 0644 and contains only
`{"slot":"primary"}` or `{"slot":"backup"}`; absent means primary. Do not
reuse a trading API key in an RPC URL. No URL or environment value in UI,
audit or configuration backups. Primary local TOML must be readable by the
probe group; match any locally installed Cronos environment override in probe
unit securely, otherwise public test may differ from worker's actual primary
and does not prove its reachability. Existing service files remain intact.
Test target Ubuntu systemd sandbox, publication permissions, active invocation,
RPC/CEX and Telegram health, expiry/disconnect, and real backup selection in
stopped read-only/Dry-Run state. F09 is not a request to execute real trade.
