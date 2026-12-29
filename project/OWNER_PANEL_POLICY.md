# Owner panel policy — 2026-12-30

Supersedes earlier dashboard-specific descriptions in the Worker development
standard, particularly the Opportunities view, single-mode financial
projection and Dry-Run-only web lifecycle. The execution/CLI contracts,
risk limits, order admission, authentication and Trial safeguards do not change.

| Page | Automatic display retrieval |
|---|---|
| Dashboard | 180 seconds |
| Workers | None; on entry, manual Refresh, and after a submitted operation |
| Configuration | Existing behavior unchanged |
| Live Prices | 60 seconds; last calculated quote and observation time, including final costs when published |
| Opportunities | Removed from menus and page routes; engine opportunity evaluation still runs |
| Balances | 1800 seconds, latest stored sample separately per mode |
| Trade History | 3600 seconds; completed trades and realized/estimated profit separately |
| Live Logs | 300 seconds; at most 20 latest entries across selected Workers |
| Connections | 60 seconds; observations age out after 60 seconds, manual public probe only |
| Notifications | None; manual Refresh or explicit configuration action |
| System Monitor | 3600 seconds |
| Updates & Backup | 3600 seconds |
| Security | Existing behavior unchanged |

Pages read on entry and may be refreshed manually where a Refresh button
exists. These timings do not change the engine cycle, quote validity,
KuCoin producer cadence, provider retry or pre-trade private balance checks.
Expired quotes remain displayed as last known, never valid for execution.
Balances store the first available valid sample, then sample at most every
1800 seconds without extra provider reads; if unavailable, the old snapshot
remains with its actual saved time. The existing 30-minute default balance
refresh and execution safety rechecks are not altered. Completed-trade P&L
does not include unresolved or failed attempts and does not invent realized
profit for estimated-only records. Dry-Run results are explicitly separate.
A multiline cycle report is one event; compact diagnostic events remain.

After ordinary owner authentication, Start/Restart work for the selected
Worker in its configured Normal or Dry-Run mode, without password/OTP or
separate verification. Normal must already be locally provisioned using
the existing protected plan and credentials. If not previously provisioned,
the CLI KuCoin menu has option 4 (Provision host Normal capability) on a
production host with the service stopped, followed by selecting the mode
for the individual Worker. This does not start a Worker. A stale approval
requires local re-provisioning, not a bypass. Trial continues to reject
Normal; no command removes the trial restriction. MMFinance and Ubeswap
remain read-only. Independent restart drains only the selected Worker.
The dashboard broker never reads private credentials or grants a Normal
approval itself. Session expiry, MFA, CSRF, audit and reconciliation remain.
The existing 30-minute idle session expiration may require sign-in again
before an hour-long page next refreshes; no artificial keepalive is added.

This is a code policy, not evidence of deployment or authorization to trade.
