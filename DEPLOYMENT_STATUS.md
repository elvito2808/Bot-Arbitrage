# Deployment state — authoritative last observation, not live telemetry

Last owner observation: 2026-12-26. Update this record after every confirmed
deployment or rollback (including separate infrastructure changes). The Git
HEAD is never a substitute for the live `current` pointer.

| Item | Last verified/reported value |
|---|---|
| Repository release source | F11 transitions to protected main |
| VPS runtime slot | b8617b8eb630084e3888a71baf66b2894f7f028a (F08; last observed active) |
| Public proxy deployment revision | f63d4a241b1633e637665b12ff90b561197d6be7 (F10; owner VPS output PASS) |
| F10 public URL | https://bot.elvito.site — owner confirmed panel opened without private tunnel |
| Security | Password + TOTP, TLS on loopback, Cloudflare origin key/firewall, no extra Access login; Dry-Run guard |
| F11 runtime deployment | Pending owner VPS execution / live evidence; no new runtime SHA claimed |
| F09-B | Full Worker/panel acceptance remains incomplete |
| TLS expiry | 2027-03-24, manual DNS-01 renewal needed before expiration |

F10 did not switch the runtime release. The reported active pointer predates
F10. Do not infer the current state from repository contents. Use
`deploy/status.sh` (sanitized, read-only) on the VPS, compare its actual
pointer with the catalog, and record confirmation. If the owner has not
executed a deployment, retain the previous observation.

Never record credentials, private header keys, OTPs, wallet identifiers or
private state. Dates and SHA evidence only.
