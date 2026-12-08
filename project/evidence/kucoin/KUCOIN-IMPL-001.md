# KUCOIN-IMPL-001 delivery evidence

| Item | Result |
| --- | --- |
| Repository | `elvito2808/Bot-Arbitrage`, `main` |
| Design baseline | `1f71471282adcc9b9ceff3ac284637287435bd4f` |
| Authorized checkout | `d8b0ba68c6b0133a435b9c97ad2bb8f269954d0e` |
| Implementation | `e52fcd3f37d2d68a829a2a18cd4176919bb0effd` |
| Delivery revision | The subsequent commit containing this evidence |
| Result | Offline Classic Spot foundation and read-only entry points verified. Live account behavior and final integration remain open. |

## Mandatory source verification

Reviewed 2026-12-08. Direct documentary retrieval from the KuCoin documentation site returned proxy CONNECT HTTP 403. The public KuCoin Universal SDK and its Classic Spot OpenAPI schemas were accessible. The implementation uses SDK revision `c2f39bdb8b7d5f31cfb3fd532f9baf2f09fd8f12` as documentary evidence and does not call operational endpoints in development.

| Contract | Verified source evidence |
| --- | --- |
| Level 50 | Public Classic Spot topic `/spotMarket/level2Depth50:{symbol},{symbol}`. Pushed frames use `type=message`, `subject=level2`, two arrays of price and size, and `data.timestamp` in milliseconds. Up to 100 symbols per topic, pushes at most every 100 ms and none on unchanged book. This is the complete top-of-book channel. `/market/level2` is the separate incremental product. The adapter rejects delta shapes. |
| Public REST | Documented partial aggregated depths are 20 or 100 levels. The adapter chooses `GET /api/v1/market/orderbook/level2_100?symbol=…`, weight 2, using `time`, string `sequence`, asks and bids. `GET /api/v2/symbols/{symbol}`, weight 4, provides base and price increments, quote increment, base bounds and minFunds. The symbol fee currency is not account-specific proof. |
| WebSocket bootstrap and limits | Public `POST /api/v1/bullet-public`, weight 10, yields token plus instance endpoint, protocol, encryption and ping timers. Connection handles welcome, acknowledged subscription and correlated application ping/pong. One connection subscribes both symbols. The client paces REST locally and honors HTTP 429 or code 429000 with reset/retry headers and fallback cooldown. It makes no claim about the owner's applicable live quotas. |
| Private reads | Classic `GET /api/v1/accounts?type=trade`, General permission, weight 5. Verify available and held funds against balance. Millisecond timestamp is checked against `GET /api/v1/timestamp`, weight 3, before HMAC-SHA256/Base64 authentication. Signing covers timestamp, method and exact path/query. The passphrase uses HMAC-SHA256/Base64. SDK signs as version 3; legacy version 2 appears in the original bot. Only account reads use API credentials. |
| FOK and settlement | Classic `POST /api/v1/hf/orders`, weight 1, documents `type=limit` and `timeInForce=FOK`. The clientOid lookup is `GET /api/v1/hf/orders/client-order/{clientOid}?symbol=…`, weight 2. `active=false` is terminal in the Classic HF schema. `GET /api/v1/hf/fills`, weight 2, supplies trade/order identities, price, size, funds, tax, fee and fee currency, with cursor pagination. Only complete fill evidence can settle the injected offline intent. No authenticated HTTP order or fills transport is wired. |

Official source links:

- [Classic Level 50 and incremental specifications](https://github.com/Kucoin/kucoin-universal-sdk/blob/c2f39bdb8b7d5f31cfb3fd532f9baf2f09fd8f12/spec/ws/openapi-spot-public.json) · [SDK heartbeat and connection lifecycle](https://github.com/Kucoin/kucoin-universal-sdk/blob/c2f39bdb8b7d5f31cfb3fd532f9baf2f09fd8f12/sdk/python/kucoin_universal_sdk/internal/infra/default_ws_client.py)
- [Classic Spot Market schema](https://github.com/Kucoin/kucoin-universal-sdk/blob/c2f39bdb8b7d5f31cfb3fd532f9baf2f09fd8f12/spec/rest/api/openapi-spot-market.json) · [Depth documentation](https://www.kucoin.com/docs-new/api-3470165) · [Symbol documentation](https://www.kucoin.com/docs-new/api-3470159) · [Public token documentation](https://www.kucoin.com/docs-new/api-3470294) · [Time documentation](https://www.kucoin.com/docs-new/api-3470156)
- [Classic account schema](https://github.com/Kucoin/kucoin-universal-sdk/blob/c2f39bdb8b7d5f31cfb3fd532f9baf2f09fd8f12/spec/rest/api/openapi-account-account.json) · [Accounts documentation](https://www.kucoin.com/docs-new/api-3470125) · [SDK signer](https://github.com/Kucoin/kucoin-universal-sdk/blob/c2f39bdb8b7d5f31cfb3fd532f9baf2f09fd8f12/sdk/python/kucoin_universal_sdk/internal/infra/default_signer.py) · [Authentication documentation](https://www.kucoin.com/docs-new/authentication)
- [Classic Spot Order schema](https://github.com/Kucoin/kucoin-universal-sdk/blob/c2f39bdb8b7d5f31cfb3fd532f9baf2f09fd8f12/spec/rest/api/openapi-spot-order.json) · [Add Order](https://www.kucoin.com/docs-new/api-3470188) · [Lookup by clientOid](https://www.kucoin.com/docs-new/api-3470182) · [Fill list](https://www.kucoin.com/docs-new/api-3470180)
- Read-only reference review at Arbitrage-multi-Dex `8846d88be7e3c5993dbd77eb23346935218b04db` and arbitragebot `261789ebba51694b783dd17710805528d9275019`. The predecessor disabled IPv6 globally. This implementation keeps address-family selection within KuCoin's TLS transport. [KuCoin reference](https://github.com/elvito2808/Arbitrage-multi-Dex/tree/8846d88be7e3c5993dbd77eb23346935218b04db/arb_kucoin) · [Connection and order reference](https://github.com/elvito2808/Arbitrage-multi-Dex/blob/8846d88be7e3c5993dbd77eb23346935218b04db/arb_connections/kucoin.py) · [Zilliqa main](https://github.com/elvito2808/arbitragebot/blob/261789ebba51694b783dd17710805528d9275019/main_bot.py) · [Zilliqa logging](https://github.com/elvito2808/arbitragebot/blob/261789ebba51694b783dd17710805528d9275019/logging_utils.py) · [IPv6 deployment history](https://github.com/elvito2808/arbitragebot/blob/261789ebba51694b783dd17710805528d9275019/deploy.sh)

## Implementation and verification

- `kucoin/client.py`, `transport.py` and `config.py` implement shared market data with atomic per-symbol updates, source and timestamps, freshness, scoped IPv4, read-only balances, independent 10-second observations, and 300-second balance caching. A reconnect drops WS snapshots and preserves the per-symbol watermark. HTTPS and upgraded WebSocket endpoints are fixed to the reviewed Classic hosts. The transport does not follow redirects or configure a system proxy or OS networking rules.
- The full-size `Decimal` depth walk exposes gross size, target net size, tradeable gross depth, weighted price, gross value, fee amount/currency, net quote value and expiry. The 0.1% fixed rate is a configurable estimate. Quote-fee estimates round conservatively in quote units. A base-fee plan requires explicit rounding policy and an exact achievable net amount. The estimate uses the supplied rounding increment and ceiling model. KCS quotes need a fresh credible valuation and increment. KCS FOK sells stay blocked because a limit floor does not bound maximum KCS debited on better fills. Unknown deduction, incomplete depth or unsupported precision blocks actionable pricing. The owner-facing indicative quote-fee estimate is labeled and is not supplied as actionable data.
- `kucoin/orders.py` implements offline-only order planning with 0.01% slippage from the worst consumed level, restrictive tick rounding, fresh depth and profit recheck, available-balance checks, and durable clientOid/intent. UNKNOWN and ANOMALOUS remain locked across restarts. Lookup must identify the expected terminal order. The port provides complete fills, and actual fees, tax, size, funds and price bounds determine settlement. Unsupported or inconsistent accounting stays locked. Timeout does not trigger a retry. The 30-second budget is passed through the injected lookup/fill port. Shared durable reservations, canonical live paging and cross-venue sequencing remain later-stage work.
- `kucoin/worker.py`, `kucoin/__main__.py`, and `tools/check_kucoin.py` reuse the per-worker logging and provide owner-only read paths. Manual reload validates controls before applying changes. No shipped entry point has a trading port or a Normal switch. The existing `MarketQuote` adapter is exercised with both symbols and remains available to future integration. The accepted DEX implementations, Worker files, and their deployment, fee, settlement and shared reservation requirements were preserved.
- `.env.example`, `README.md`, `ROADMAP.md`, `requirements.txt`, and `tests/test_kucoin.py` supply configuration, instructions, evidence and tests. The only new direct dependency is `websocket-client==1.9.0`. Development used Python 3.12.14.

Test commands from the repository root:

```sh
/tmp/mission-venv/bin/python -m tools.run_offline_tests
/tmp/mission-venv/bin/python - <<'PY'
import unittest
from tools.run_offline_tests import deny_sockets

deny_sockets()
suite = unittest.defaultTestLoader.discover("tests", pattern="test_kucoin.py")
assert suite.countTestCases() == 20
raise SystemExit(not unittest.TextTestRunner().run(suite).wasSuccessful())
PY
/tmp/mission-venv/bin/python -m pip --disable-pip-version-check check
git diff --check
```

Baseline **45/45**, KuCoin **20/20** and final suite **65/65** passed with socket creation denied. Dependency and whitespace checks passed. Early tests exposed an incorrect fixture expectation about an achievable base-fee size. The replacement fixture covers a genuine gap on a base-fee sell. An HTML HTTP 429 fixture also exposed excessive fallback cooldown when a valid `Retry-After` was supplied. The limiter now uses the strongest supplied applicable header and falls back only in their absence. Tests cover both symbols, stale and malformed snapshots, heartbeat and recovery, limiting, funds, fee currencies, tick rounding, exact size, profit recheck, synthetic authentication and reconciliation, durable duplicate prevention, side-effect-free Simulation, RELOAD, and transport redaction.

## Owner VPS procedure, deferred until all development stages end

1. Install the pinned requirements, then run `.venv/bin/python -m tools.run_offline_tests` on Linux.
2. Run `.venv/bin/python -m tools.check_kucoin` for public depth, or `.venv/bin/python -m kucoin` for continuous read-only Level 50/REST observation. Check both symbols, timestamps, reported source, size, availability and whether the network requires local `KUCOIN_IPV4=1`.
3. If desired, configure a General/read-only Classic Spot key locally in `.env` and pass `--balances` to the diagnostic. Check accessible Spot and held funds. Do not copy credentials, signed headers or token URLs into evidence.
4. Independently confirm Classic account mode, fee currencies, fee rounding, any fee discounts/tax and KCS valuation policy, using read-only account settings or records already available to the owner. Public source and fixtures do not establish the owner's settings. Record sanitized observations only.

No live connectivity tests, VPS diagnostics, real orders, cancels, transfers or withdrawals were executed. The next project stage was not started.
