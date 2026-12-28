# QS05 — installed shared runtime and operator integration

Checkpoint CP-QS05-20261228. Owner session date 2026-12-28. Scope approved by
the owner's instruction to execute QS05, under Framework 2.0.0, QS-REQ-02 and
QS-PLAN-02. Author offline gates passed; acceptance and independent QS06
review remain pending.

## Verified baseline and boundary

- Parent topic commit: `b01a2559b1233d5ff2f52a7426a048cb4782ba3c` (QS03 + QS04).
  Parent tree: `d54d9fc363dd32c1fc8c91068d0f2f8d0b63e535`.
- Actual main observed: `7189a5aeaceb1ab08bc3652af2965513378db634`.
- Development only on `feature/quickswap-execution`. One non-forced
  fast-forward publication conditional on the original branch head and
  identical staged tree. No merge, VPS change, real order, funded signing,
  secret access, deployment or mode activation.
- Last owner-observed VPS: `e5ef9d895607b5c85e2aaff6bb13734f021d535c`.
  No new VPS evidence; deployment record remains unchanged.

## Implementation and decisions

- Managed `metis_service` dispatches to a real shared composition only after
  explicit opt-in and explicit protected plan-bound approval. Reuses the
  existing metis-bot service, service/host fence and Telegram cooperative
  controller, without a Worker-owned lifetime lock. The separately installed
  read-only Polygon peer must be inactive and disabled. This physical
  lifecycle choice intentionally differs from separate service-per-Worker
  control: either logical trading Worker invokes one group Safe Stop /
  Dry-Run start/restart. Route enable flags, timing and opportunity scans
  remain independent; MMFinance and Ubeswap remain read-only.
- Public KuCoin price manager uses one independent 15-second refresh loop,
  exact market/size/revision requests for NetSwap and fixed 10,000 ORBS
  QuickSwap, and configurable validity (General, default 15 seconds).
  Workers consume fresh cache only, skip stale/missing prices without waiting.
  Approved stablecoin accounting remains 1:1, no conversion/validation.
- One verified KuCoin Classic Spot UID, common financial coordinator,
  exact-identity journal, shared balance refresh/reservations, and original
  DEX-first/FOK-second policy. Independent DEX read budgets, configured retry,
  liquidity, reserve, balance timings, loss/profit rules and receipt checks
  are wired. Paper path uses a shared atomic no-reset ledger, no private keys.
- Configuration includes fixed ORBS/USDC.e pair and independent settings,
  inherits peer timing, preserves original config archive integrity, uses
  stopped-only guards and binds approval to settings, selected RPC slots
  and explicit paper allocation. The default shared-service selector is off
  to avoid silently changing the existing deployment. Shared-mode selection
  cannot be reversed through settings after a shared paper/account ledger
  exists. Old unrecognized/open legacy execution history blocks migration.
- Root local CLI menu: settings, paper allocation, new Polygon journal under
  host fence, protected local credentials, shared balance/trade/recovery and
  live price status. Existing account and original exact journal retained.
  Normal requires owner CLI and separately verified review/fee/token/POL
  evidence; no guessed production cap, minimum profit or live valuation.
- Web integration: logical group status and authorization, exact live
  ORBS/USDC.e and ORBS/USDT projections, decision/available balance data,
  history route filter and CSV units, alerts, event log, native POL reserve,
  physical systemd resource accounting and Polygon journal metadata.
  Paper and recorded real data remain separate. Existing authenticated
  CSRF-restricted API, fixed unit and file paths, and no-web-Normal-start
  restrictions preserved.
- Stop disarms new admission between actions; pending/unknown or incomplete
  history prevents verified stop and further joint financial admission.
  Other route may still observe. No force or automatic replay. On process
  exit all worker threads join before releasing financial fence. Original
  credential and SQLite files preserved; Polygon journal creation is an
  explicit stopped-only local operation; private existing backup includes
  new history and validates copied SQLite files. Installer verifies the
  selected composition without importing other DEXs into independent
  NetSwap CLI/runtime modules.
- Readiness and operator instructions: [SHARED-QUICKSWAP.md](../../../deploy/SHARED-QUICKSWAP.md).
  Normal qualification is a protected, fail-closed boundary, not a live
  certificate or valuation service. An independently reviewed mechanism
  to provide fresh POL valuation and verify account fee/token/market policy
  is required in QS06. No production endpoints, account credentials or
  actual systemd units were exercised in these offline tests.

## Author offline verification

| Gate | Result |
| --- | --- |
| `.venv/bin/python -B tools/run_offline_tests.py` | 500/500 PASS, 20.093 s |
| `.web-venv/bin/python -B web/tests/run_offline.py` | 44/44 PASS, 14.674 s |
| Core Python dependency check | PASS, no broken requirements |
| Web Python dependency check | PASS, no broken requirements |
| `npm run build` (web/frontend) | PASS: TypeScript + Vite |
| Git whitespace check | PASS |

Total 544 passing tests (534 preceding stage + eight core and two web
tests). Added coverage: managed entry dispatch, exact selected plan and
stale approval, shared physical lifecycle/peer conflict, real bound paper
composition with fixture public depth/RPC and both simulated fills,
QuickSwap quote/balance/opportunity and journal history projection,
no-reset preservation of previous paper data, fixed-path Polygon bootstrap
and shared journal verification, reviewed evidence freshness/account
identity, safe stop with held gate or open journal and no premature stop,
web group action validation and HTTP trade filter. Prior DEX independence,
legacy mode, security and all other offline regression tests pass. No
browser visual check against a deployed dashboard. No live market,
production network, VPS or production funds tested.

## Next gate

QS06 independent review and complete safety/qualification gate, including
production runtime, actual RPC/market availability, verified ORBS trading
fee and policy, fee cap/reserve/threshold and independent live POL pricing
evidence. QS07 reviewed release and separately approved server action.
Until then, not ready to activate Normal or deploy this checkpoint.
This report records author evidence before Git publication; remote exact
commit/tree and branch verification are separate.
