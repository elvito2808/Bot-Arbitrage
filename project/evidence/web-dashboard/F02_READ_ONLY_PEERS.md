# F02 — read-only peer services implementation checkpoint
2026-12-23 | Agent 0 | IN PROGRESS (not F02 PASS)
 
F01 passed and remains the foundation. Implemented the independent read-only
quote loop for MMFinance, QuickSwap and Ubeswap in peer_worker.py. Only the
chosen DEX client is imported; MMFinance always calls qualify(account=None)
and QuickSwap/Ubeswap call quote(), never prepare(). No account/signer/order
port, no financial execution lock and no shared state directory. Each service
has a fixed private per-worker flock, bounded read budget and stop cancellation.
Snapshot JSON is atomically replaced, with per-run sequence/identity,
invocation if provided, timestamp, expiry and unit-aware engine amounts.
Unavailable/expired observations replace any prior successful snapshot with
null instead of reusing stale prices; runtime exception text is not emitted.
The process exits with a safe error if ownership or snapshot persistence fails.
Service template deploy/bot-peer@.service.example is not installed or enabled.
Provision separate non-root accounts and directories for exactly the three
registry IDs in later authorized deployment; block the trading/account paths.
No change to the original installed NetSwap or Telegram units.

## Evidence
The existing offline runner denied socket/socketpair; 358 tests OK (15.817s):
351 prior plus 7 peer tests, including no duplicate lock, distinct state dirs,
stop boundary, error/expired quote handling, no account on Cronos, exact
atomic data and persistence failure. pip check succeeded. No live RPC, no
background daemon installed, no VPS/DNS/production update.

## Remaining F02 gate
Implement the tightly scoped broker, verified systemd status/operation results,
shared safe NetSwap controls with CLI/Telegram compatibility, reboot intent,
web session/operation authorization, and actual API/UI linkage. The peer
snapshot reader/stream follows F04; F03 schemas and per-worker settings are
not yet wired. NetSwap Normal activation remains unapproved for live operation.
The UI intentionally continues to show unknown/disabled control until the
broker is implemented and validated. Peer unit template should be verified
against the real Ubuntu installation and start/stop tested only under authorized
read-only trial. F02 is NOT complete.
