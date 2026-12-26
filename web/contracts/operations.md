# F06 — Notification and system operations contract

Four allowlisted operations through the same authenticated Unix broker:

| API | Effect |
|---|---|
| GET /api/v1/notifications | Public preferences, revision, current companion invocation-gated metadata and recent delivery states |
| POST /api/v1/notifications/save | Exact preference schema, optimistic revision, operator lock, durable atomic root-owned write |
| POST /api/v1/notifications/test | One fixed test request to the existing owner; optimistic revision and 120-second persistent cooldown |
| GET /api/v1/system | Read-only Linux host, systemd resource accounting, journal file metadata and structured worker warnings/errors |

The two POSTs require same-origin JSON, authenticated session, CSRF, explicit
UI confirmation and before/after audit. No arbitrary message, recipient,
Telegram token, chat/user ID, command, unit, file path, URL or process signal
is accepted. The existing CLI remains the credential provisioning/rotation path;
the web process and root broker never read the companion credential files or DB.

## Notification scope and delivery

The root-owned, non-secret /etc/bot-dashboard-notifications directory is
created by the F09 tmpfiles template. policy.json contains only global enable,
minimum importance (INFO/WARNING/ERROR), and five automatic event toggles
(trade, opportunity, service transition, repeated error, recovery). New
automatic NetSwap alerts respect these settings; existing Telegram commands,
their responses, manual tests and already queued automatic messages are
unchanged. Existing error frequency, trading logic, control and retry policies
are preserved. Missing file uses existing all-enabled behavior; malformed
policy preserves legacy alert behavior and does not report an applied revision.
The three read-only peer workers retain their independent structured logs;
they do not yet have Telegram alert producers. Their errors are visible in
System Monitor and Live Logs.

The broker writes a single non-secret test.json mailbox, containing ID and
two-minute validity. It is not a direct Telegram call. The companion consumes
it with a durable watermark and one fixed message. A test is removed from the
queue and marked unverified *before* attempting send: definite provider
rejection is failed, acknowledged send is sent, and ambiguous network failure
is unverified, never automatically repeated. Expired tests are removed.
Rate limit is persistent across web/broker restarts. A requested test is not a
claim that it has been sent.

The companion adds bounded delivery metadata to its own existing SQLite DB;
no message bodies are in the new projection. The latest 40 rows, queue count
(including command responses), timestamp and applied settings hash are
published atomically under its own RuntimeDirectory. Internal history retains
100 recent entries plus still-queued entries; existing pre-F06 deliveries are
not synthesized. The broker gates the snapshot on active invocation and a
45-second freshness limit. History returns after the companion restarts;
it is unavailable when the current snapshot is not trusted/available.
Unverified means an attempt may or may not have reached Telegram; sent means
Telegram accepted the request, not that the owner read the message.
Existing automatic alerts retain normal retry behavior.

## System monitor scope

Linux /proc/stat delta (approximately 250 ms), /proc/meminfo, loadavg,
uptime, /proc/net/dev non-loopback counters and rates, and statvfs for root and
managed bot state: measured server data only, no external probes. The fixed
systemd registry includes four workers, Telegram service/socket, web service
and control socket. Active state, result, PID, memory, cumulative CPU time,
tasks, restarts and uptime are read-only and unavailable when not reported.
Resource accounting enabled in service templates. Per-service and host
sampling timestamps are separate. Network rates are aggregate interface
counters (virtual interfaces can overlap physical traffic), not Internet
throughput tests. CPU time is not per-worker percentage. UTC timestamp and
timedatectl NTP synchronization (when available); HTTPS indication describes
the current browser transport only, not a certificate-expiry inspection.
Journal paths are fixed and stat-only: size/mtime is not integrity/readiness.
Recent warning/error rows come from existing four-worker bounded structured
logs (20 latest), not unfiltered system journal text. Service result and
unavailable source coverage are explicit. No arbitrary command, journal
read, credential access, root privilege for web, or lifecycle mutation.

Templates are uninstalled during F06. Actual Ubuntu unit/accounting, NTP,
TLS, journal paths, companion delivery and credentials remain F09 acceptance.
