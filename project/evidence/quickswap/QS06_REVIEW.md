# QS06 — independent advisory review, corrections and isolated gates

> Historical review. Owner decisions of 2026-12-29 and superseding implementation are recorded in [QS06_OWNER_POLICY.md](QS06_OWNER_POLICY.md). External qualification requirements below no longer apply to the managed owner-fixed plan.

Date: 2026-12-28 (owner session). **Offline correction and verification:
PASS. Live qualification: BLOCKED. Normal approval: NOT GRANTED.** QS07
release/activation is a separate owner decision. No live order, wallet
signature with production material, credential access, VPS action or merge
occurred in QS06.

## Scope, authority and inputs

- A: Agent-Management-Framework 2.0.0, immutable pin
  `95ea56940489ec864d22cab23ad7149e38e6ad5a`; read-only. B: Bot-Arbitrage;
  protected main `7189a5aeaceb1ab08bc3652af2965513378db634`.
- Reviewed exact QS05 commit
  `be72a7648499692f24a8c5d470360482dcc07f40`, tree
  `fff219fe7bf7a57e7c4a9fec3cda19f3529d1f5f`. Continue approved
  QS-REQ-02/QS-PLAN-02 on `feature/quickswap-execution`. Agent 0 sole writer.
- Three read-only advisory reviewers (execution, operations/security,
  public sources). They did not alter code or contact private accounts or
  production server. Treat their returned findings and synthetic reproductions
  as independent advisory verification, not separately signed Framework role
  acceptance packets or owner acceptance. Agent 0 applied corrections and ran
  final isolated gates; final minor additions were author-tested.
- Owner explicitly confirmed during QS06: maximum POL fee per transaction
  **0.5 POL** (500000000000000000 wei), protected reserve **5 POL**
  (5000000000000000000 wei), minimum net profit **0.2 USDT**.
  Existing threshold rule is strictly greater than minimum. Settings map to
  `qs_fee_cap`, `qs_reserve`, `qs_profit_threshold`; exact conversions
  tested. These are approved inputs for later stopped-only panel/CLI save,
  not a mode/transaction permission and not a change to the live profile.
  No default arming, paper inventory or paper POL valuation inferred.
- Preserve 10,000 ORBS per cycle, ORBS/USDC.e versus ORBS-USDT,
  15-second independent KuCoin producer, configurable validity default
  15 seconds, one verified KuCoin account, independent DEX cycles and
  coordinator-owned financial admission. All stablecoins retain owner's
  1:1 accounting convention, no conversion/rate check. Preserve NetSwap's
  DEX-first and one frozen FOK after verified success, no blind replay.

## Independent observations and corrections

| Finding on exact QS05 | Status after correction |
| --- | --- |
| Synthetic FOK sent after frozen fee proof expired during slow balance refresh. | Revalidate immediately before durable intent and through transport authorization; cap completion dispatch by frozen fee expiry. If no intent yet and insufficient proof, durable INCOMPLETE; if intent exists, exact-identity UNKNOWN hold. |
| Synthetic DEX signed and sent after account fee qualification revoked during preparation. | Initial and retry DEX admission rechecks frozen FOK eligibility and fresh market plan, including sign/send phase authorization; final Polygon writer also checks static token review validity and current local POL mark. No stale new exposure. |
| One mutated ORBS cached fee_bound field accepted; false profit/reservation. | Recompute exact fee, base size, fee_bound, KCS debit against request, increments and limit; reject corrupted frame. Legacy METIS fixed calculation unchanged. |
| Separate ClassicRest instances had fragmented 429 pacing/cooldown; DNS/TLS could consume POST permit. | Shared public/private quota state across group public producer, credential-free POL reader, account reader and order ports; explicit TLS connection before final POST guard. POL-USDT public-only, cannot be ordered. |
| Stale POL or fee record blocked startup even for exact pending history. | Given original credentials, matching approval and parseable static review, expired evidence permits recovery-only start for pending trades; no new admission in that invocation. Restart reconciles only already submitted IDs, does not recreate lost in-memory hedge or retry authorization. |
| Changed review under same Normal approval survived restart; boot ignored group approval. | Complete schema-2 static review bound to approval fingerprint; altered review needs new explicit approval. Boot rejects stale group approval. Live marks never mutate approved document. |
| Old release could reset integrated paper balances retaining old trades. | Managed/unmanaged legacy startup and boot refuse integrated history; code switch under idle guard refuses a sealed target without compatible shared-history version in bot and web. Independent synthetic reproduction uses old release's PaperLedger(new_session=True). |
| Trial unit prohibits Normal and loads no credentials; Polygon backup RPC belongs to another group. | Intentionally retained safety drop-in; activation and narrow backup-read ACL are QS07 prerequisites, not bypassed. |
| Static qualification expiry with valid approval and no pending can cause systemd Restart=on-failure loop. | Operational blocker for installed Normal: explicitly review deterministic readiness exit/restart policy in QS07. Do not remove trial safety or use force stop. |

Advisory tests: execution reviewer baseline 32/32 target tests passed but
three additional synthetic unsafe behaviors reproduced; re-review 50/50
passed after fixes. Operations reviewer baseline 77/77 isolated tests passed
but demonstrated downgrade and changed-review defects; re-review 30/30
targeted seccomp tests passed. These counts overlap the full suites and are
not additive. All tests are fixture-based. A managed recovery-only
composition test now exercises an expired static review, original IDs and
disabled admission; exact journal/reconciliation behavior is covered in
shared execution tests. Full real recovery needs owner-controlled validation.

## Public qualification and separate runtime evidence

Reference-level checks confirmed:
- QuickSwap [official Polygon V2 router/factory](https://docs.quickswap.exchange/overview/contracts-and-addresses)
  match configuration. [Official Orbs announcement](https://www.orbs.com/orbs-is-now-live-on-quickswap/)
  confirms Polygon ORBS contract and pool market. Pool identity corroborated by
  [Token Terminal](https://tokenterminal.com/trading/polygon/0xb2b6d423e535b57aad06e9866803b95fb66152ea).
  Circle's [USDC documentation](https://help.circle.com/support/en/usdc-supported-blockchains-minting-redemption-faqs?id=support_article_view&sysparm_article=KB0010590)
  identifies the exact quote token as bridged USDC.e, not native USDC; no price
  conversion or stablecoin-rate validation was conducted.
- Polygon [native POL gas](https://polygon.technology/blog/matic-to-pol-migration-is-now-live-everything-you-need-to-know).
- Official KuCoin listings [ORBS](https://www.kucoin.com/announcement/en-orbs-gets-listed-on-kucoin),
  [METIS](https://www.kucoin.com/id/announcement/en-metis-gets-listed-on-kucoin),
  [POL](https://www.kucoin.com/announcement/id-polygon-ecosystem-token-pol-gets-listed-on-kucoin)
  establish market identities, **not current trading availability**.
  Official [symbol](https://www.kucoin.com/docs-new/rest/spot-trading/market-data/get-symbol)
  and [order book](https://www.kucoin.com/docs-new/rest/spot-trading/market-data/get-part-orderbook)
  docs establish public no-key endpoints. [Actual fee](https://www.kucoin.com/docs-new/rest/account-info/trade-fee/get-actual-fee-spot-margin)
  is authenticated, symbol-specific and cannot establish fee debit currency,
  discount, tax and rounding behavior by itself.

Public live endpoint attempts for ORBS, METIS and POL symbol JSON and
level2_20/100 orderbooks inaccessible in this environment; direct outbound
allowlist excludes KuCoin/Polygon RPC; Blockscout Polygon registry verified
chain 137/POL but further address inspection returned HTTP 402 quota
exhausted (no retry or bypass). No actual current reserves, code hashes,
token transfer/upgrade policy, executable size/depth/increments, account fee
or POL mark qualified. The protected schema-2 record was NOT created on a
production host or fabricated.

New runtime mechanism (implementation and synthetic evidence only):
- Separate credential-free `POL-USDT` ask-book observations every 15 seconds,
  with conservative worst observed ask covering the configured maximum gas
  expenditure and source age <=15 s. This is separate market data, **same
  exchange**, not independent exchange diversification or guaranteed future
  price. No POL order is allowed. Failed/stale/shallow mark invalidates it,
  no guessed replacement. Actual POL spent remains exact; bounded USDT
  valuation is not exact realised USD profit.
- Dedicated verified shared-account client periodically reads actual ORBS
  maker/taker symbol fee data (15-second refresh, 60-second evidence ceiling).
  It must match reviewed fee rate, account, USDT debit/rounding/tax/discount
  policy. A positive reported tax or mismatch invalidates it; missing tax
  fields are not proof of no tax. Review must independently establish policy
  and owner must not change exchange fee settings while armed.
- Static schema-2 review includes root-controlled, exact chain/pair/wallet/
  account/revision and runtime bytecode hashes for five contracts. Compare
  observed hashes at pinned and recent blocks; verify static validity at final
  dispatch. Code hashes alone do not prove proxy implementation/storage,
  upgrade/admin control or no fee-on-transfer. Real contract behavior needs
  independent qualification. Changes require new review and explicit approval.
- Frozen completion evidence includes original fee expiry. With a 60-second
  observation ceiling, a long DEX confirmation may leave a durable INCOMPLETE
  hold even when new observations match old rate. Preserve fail-closed policy
  until real finality/latency measured and any alternative explicitly approved.
  No guarantee that the FOK fills or system makes profit.
- Public-only reproducible owner-side check:
  `python -B -m tools.check_qs06_public --metis-amount 50 --pol-cap 0.5`
  (use actually configured METIS amount, separately for both pools if different).
  No account reads, sign/send, qualification write, automatic approval or
  private endpoint access. Printed public observations are not certificate.
  Requires actual network-accessible host; only help path exercised here.

## Agent 0 final isolated gates

| Command | Observed result |
| --- | --- |
| `.venv/bin/python -B tools/run_offline_tests.py` | 511/511 PASS, 19.819 s; Linux seccomp denies sockets. |
| `.web-venv/bin/python -B web/tests/run_offline.py` | 44/44 PASS, 14.606 s; isolated offline. |
| Python dependency checks (both venvs) | PASS: no broken requirements. |
| Frontend `npm run build` | PASS: TypeScript + Vite. |
| `git diff --check` | PASS. |

Total **555 passing offline tests**, 11 new core tests compared to QS05.
An initial plain unittest invocation (not the supported isolated runner)
reported two socket-denial checks failing and missing web import path;
classified as runner error, corrected to required repository harness. During
correction a legacy synthetic paper fixture needed explicit mode 0600 to
match installed UMask=0077; production permission check was not loosened.
Intermediate test runs failed during this correction; final supported
isolated gates supersede them.

## Release blockers and next gate

1. Preserve trial safety, owner review and exact protected main/ref/backup.
   Do not merge/deploy in QS06. No new VPS runtime observation; last recorded
   deployment unchanged as a historical record, not a current observation.
2. Owner-approved QS07 **Dry-Run only** validation on actual host: live public
   markets, both worker quotes, cache source age/refresh, simultaneous
   opportunities, no duplicate execution, status/history/alerts, RPC routes,
   safe stop, compatible rollback and protected dashboard. Save owner risk
   inputs via stopped-only UI/CLI; require a separate explicit paper POL
   assumption and hypothetical balances.
3. Before any Normal request: qualified live Polygon code/proxy/token/receipt
   behaviour, full market depth/metadata and account-specific private
   read-only fee policy, original-account and wallet identity, verified
   allowance and funds with cap/reserve/threshold, live fresh POL source,
   measured finality/fee-expiry implications, explicit credential isolation
   and deterministic restart policy. Validate shared backup RPC permissions
   for actual service UID if chosen. No private inputs to chat/Git.
4. Unknown/partial/incomplete history intentionally keeps shared admission
   held; recovery only original identities. No automatic hedge after restart,
   no automatic release, no secret rotation during pending, no forced stop.
   Missing/changed static approval or original credentials still blocks
   recovery start, requiring local reviewed manual continuity procedure.
5. Owner acceptance and exact release approval outstanding. Prepublication
   report does not establish remote commit/tree or deploy acceptance; verify
   branch after non-forced publication.
