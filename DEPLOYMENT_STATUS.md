# Deployment state — authoritative last observation, not live telemetry

Last owner observation: 2026-12-29 (owner supplied read-only VPS status output; F11 activation previously observed on 2026-12-28). Update this record after every confirmed deployment or rollback (including separate infrastructure changes). Git HEAD is never a substitute for the live `current` pointer.

| Item | Last verified/reported value |
|---|---|
| Repository release source | Protected main (F11) |
| VPS runtime slot | e5ef9d895607b5c85e2aaff6bb13734f021d535c (F11; confirmed pointer and catalog active) |
| Previous runtime slot | b8617b8eb630084e3888a71baf66b2894f7f028a (F08; catalog previous; retain) |
| Public proxy deployment revision | f63d4a241b1633e637665b12ff90b561197d6be7 (F10; owner VPS output PASS) |
| F10 public URL | https://bot.elvito.site — owner confirmed access without SSH before F11 and reported successful post-F11 login; QS07 login test pending |
| Security | Password + TOTP, TLS on loopback, Cloudflare origin key/firewall, no extra Access login; Dry-Run guard |
| F11 runtime deployment | Reviewed release tests PASS; verified backup and atomic switch PASS; local TLS health OK; activation PASS |
| Workers | 2026-12-29 output appears inactive for all four; service labels partly garbled, exact service state and hard Dry-Run guard must be rechecked by release gate; no real orders authorized |
| Maintenance | Catalog active matches pointer; previous recorded; no pending/running maintenance |
| F09-B | Full Worker/panel acceptance remains incomplete; QS07 shared Dry-Run trial pending |
| TLS expiry | 2027-03-24, manual DNS-01 renewal needed before expiration |

F11 activated from main. The health endpoint still reports phase F08 by design of the app; the actual current pointer and catalog, not that phase label, establish runtime identity. Transient connection failures during service startup resolved to health status ok. The activation script reported success. Record actual service status on next observation; no external login or full panel acceptance is inferred from this output.

## QS07 readiness observation

Owner approved preparing the reviewed main release and a Dry-Run trial on 2026-12-29. Read-only status showed the current pointer and active catalog still match F11; previous slot unchanged, both runtime aliases intact, upstream unknown and no pending/running maintenance. Service labels in the pasted output were partially garbled; do not infer precise states beyond the observed sequence. Recheck all installed guards and idle units at activation. No QS07 VPS release or shared ledger migration observed yet.

## Storage inventory (owner output)
- Filesystem: 19G total, 9.5G used, 9.4G available.
- Five release slots, each approximately 276M. Retain active e5ef9d895607b5c85e2aaff6bb13734f021d535c and previous b8617b8eb630084e3888a71baf66b2894f7f028a.
- Other observed slot names (not yet authorized for live cleanup without acceptance and fresh safety checks):
  - 428528bd8a799138d9a364442cccda95d182a389
  - a56625512d3721f5b84863ca794d35df07a45827
  - f9d9e56d3f5325b6ce950d0479a32e060a99ec11
- /root/Bot-Arbitrage (97M), /root/Bot-Arbitrage-web-trial (3M), /opt/metis-bot-legacy-d660cb5 (91M). Do not remove the original Git checkout: the trial checkout may be a linked worktree. Audit and backup before any legacy path cleanup.
- Seven integrated branches were deleted after main merge. Retain feature/web-admin-dashboard temporarily until owner confirms post-F11 panel operation and rollback plan is reviewed. No obsolete runtime directory has been deleted.
- A documentation-only record update to main does not require redeploying the runtime.

Use `deploy/status.sh` (sanitized, read-only) on the VPS when a fresh observation is needed. Compare actual pointer with catalog, and record confirmation. Never record credentials, private header keys, OTPs, wallet identifiers or private state.
