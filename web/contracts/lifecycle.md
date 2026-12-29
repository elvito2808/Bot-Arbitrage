# F02 lifecycle API and privilege boundary

The unprivileged FastAPI process (dedicated bot-dashboard UID) connects only
to the fixed Unix socket /run/bot-dashboard-control/control.sock when
DASHBOARD_CONTROL=1. The root-owned Accept=yes systemd socket and one-request
broker validate kernel peer UIDs, bounded JSON, exact request keys and
allowlisted worker/action pairs. No arbitrary executable, unit, file path,
RPC endpoint, credential or account input is accepted. No trading from the
web is authorized in F02. The examples are deliberately uninstalled.

- GET /api/v1/overview and GET /api/v1/workers: authenticated read-only
  observations of the four fixed units. Unknown fields are null; running
  count is null unless all units were observed. PID and uptime refer to
  systemd, not strategy readiness. Mode is configured mode, reboot intent is
  stored intent, not a guarantee of next boot. Revision binds status, mode,
  intent, invocation and available actions.
- POST /api/v1/workers/{id}/actions: authenticated same-origin request,
  X-CSRF-Token, JSON {"action":"start","expected":"<64 hex revision>"}. Strict
  schema; permitted action list comes from the observation. Audits requested
  and result using fixed event names. No raw process output is returned.
  HTTP 200 = verified postcondition, 409 = stale/denied/busy, 503 =
  unavailable or outcome not verified. Invalid worker 404; schema 422.
  Never automatically repeat a mutation after timeout/disconnection.
- Peers: start, safe stop (clear boot enablement and stop), restart (only
  start after clean stop), enable/disable on boot. Enable/disable does not
  start/stop a unit. Independent per-unit locks and states.
- NetSwap and managed QuickSwap: cooperative safe stop and selected-Worker
  start/restart in configured mode after owner sign-in; Normal requires the
  existing matching local host approval and is unavailable on Trial.
  Select Normal locally; select Dry-Run only after stopped/reconciled.
  Reuse CLI preflight and cooperative control. No force-kill, new Normal
  approvals from the broker, credential access, or network readiness probe.
  See [owner panel policy](../../project/OWNER_PANEL_POLICY.md).
  The boot helper preserves only existing matching authorization plus intent.
- Lifecycle lock files are fixed root-owned inodes provisioned by tmpfiles.
  Installed CLI, Telegram, resume and broker serialize NetSwap operations,
  while the service ownership lock and journal guards remain in place.
  Direct privileged systemctl operations outside these channels are not
  coordinated; do not bypass the controllers. A service may fail after a
  successful observation: refresh and inspect, never assume trade readiness.

Local tests use fake systemd observations and isolated state; browser tests
use real loopback FastAPI/React with the fake systemd fixture only. F09 must
verify socket activation/peer credentials, Linux sandbox and capabilities,
unit ordering, paths/permissions, real start/stop/restart/boot restoration
and failure recovery on the target Ubuntu host, with no live trading.
