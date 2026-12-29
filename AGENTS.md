# Bot-Arbitrage — mandatory repository workflow

## Source of truth
- Default release branch: `main` (protected). It contains all four Workers,
  CLI, dashboard and deployment scripts. Always fetch/check its actual SHA at
  the start of a new task. Never ask the owner to identify a branch.
- For development, create a short-lived topic branch **from current main**;
  review changes, run tests, merge through a PR, verify main's exact tree,
  then delete only fully merged topic refs with no deploy/PR dependency.
  Do not develop on historical per-Worker branches.
- Read [DEPLOYMENT_STATUS.md](DEPLOYMENT_STATUS.md) and
  [deploy/OWNER-UPDATE.md](deploy/OWNER-UPDATE.md) first. They distinguish
  last observed VPS release from latest GitHub commit. A GitHub merge or a
  successful fetch does **not** establish deployment.
- Keep the deployment record current with exact observed runtime SHA,
  deployment-only revision, date, verification evidence and pending actions.
  Record owner-supplied output, not unverified assumptions. Never store
  credentials, IP-dependent account data, keys, OTPs, cookies or journal
  contents. Do not ask the owner to identify a SHA or manually compare branches.
- If live VPS access is unavailable and observation is needed, give the owner
  one ready-to-paste read-only status command (no editing or identification
  needed); interpret its sanitized output. Do not claim remote access.
- Do not use a chat memory or repository HEAD as proof of the active VPS slot.

## Implementation and gates
- For all new Worker development and upgrades, read the owner-approved
  [WORKER_DEVELOPMENT_STANDARD.md](project/WORKER_DEVELOPMENT_STANDARD.md)
  (v1.0.0) before planning or editing. Apply its shared policies, WD gates,
  CLI/log contracts and regression checklist; use chain-specific settings
  and the latest explicit owner decisions. Do not silently change approved
  behaviors or treat the standard as authorization to deploy or trade.
- For panel changes apply the latest [owner panel policy](project/OWNER_PANEL_POLICY.md),
  which supersedes historical web-specific descriptions without modifying execution or Trial gates.
- Preserve independent Worker trees under `dex/`: netswap, mmfinance,
  quickswap, ubeswap. Change only affected code and shared interfaces. Keep
  peer Workers read-only unless actual execution engineering and owner
  authorization are separately complete. Preserve NetSwap trial Dry-Run.
- Run core offline tests, web offline tests, dependency checks and frontend
  build. No live orders, wallet signing, exchange trading, secrets, or
  exposure of public credentials during tests.
- Use one persistent reviewed source checkout on the VPS. For updates,
  fetch main and verify exact reviewed SHA; never clone per release to a
  persistent directory. Use the existing immutable release slot test gate,
  private verified backup and atomic current pointer. Keep active and one
  known-good previous slot; review cleanup only after acceptance. Never
  delete active/previous, backup vault, state, credentials or Xray config.
- The owner confirms exact activation. No automatic installation, startup
  of Workers, Normal activation, weakened MFA/CSRF, or forced stops.
- F10 public proxy is separate, not a code release. Keep TLS, origin
  verification, Cloudflare-only 8443 firewall and Xray 443 unchanged.
  Update only the necessary services, confirm private TLS and unauthenticated
  rejection, and verify mobile/desktop owner login after an update.
