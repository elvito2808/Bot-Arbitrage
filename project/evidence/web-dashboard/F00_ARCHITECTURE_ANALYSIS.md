# F00 — Repository & Architecture Analysis
Bot-Arbitrage Web Dashboard | 2026-12-23 | Agent 0 | REVIEW (تحلیل تکمیل شده؛ انتخاب فناوری منتظر تأیید مالک)

## ۱. محدوده و مبنای تثبیت‌شده
- مخزن [Bot-Arbitrage](https://github.com/elvito2808/Bot-Arbitrage)، شاخه `feature/four-worker-cli-readonly`، [SHA d660cb53d49c005a7c5f98b794df4cabba25a45e](https://github.com/elvito2808/Bot-Arbitrage/tree/d660cb53d49c005a7c5f98b794df4cabba25a45e).
- [PR #22](https://github.com/elvito2808/Bot-Arbitrage/pull/22) باز، Draft، ادغام‌نشده؛ base: `feature/celo-ubeswap-v2` @ `9fbe7b0b70706872e465c87de581d5193b195ba9`. شاخه پیشنهادی `feature/web-admin-dashboard` هنگام بررسی وجود نداشت. مبنای F01 باید همین SHA باشد؛ اگر head عوض شد ابتدا diff و تست و تصمیم مالک درباره تغییر مبنا.
- AAF v0.2: [04e86fcba71291d4d1d14edb77787f9f9b35404c](https://github.com/elvito2808/Adaptive-Agent-Framework/tree/04e86fcba71291d4d1d14edb77787f9f9b35404c). بررسی دستورالعمل‌های AGENTS، README، authority، user profile، system principles، workflow، continuity، quality و مهارت‌های change-impact/silent-failure/trading-connector. اصل AUTH-01: فناوری/زبان جدید نیازمند انتخاب صریح مالک است؛ بررسی و پیشنهاد مجاز است، نصب/پیاده‌سازی فعلاً نه. کنترل مالی، تست زنده، استقرار و ادغام خارج از مجوز این فاز هستند.
- موجودی Git (اصلاح شمارش در بازبینی F01): tree بازگشتی کامل 186 blob دارد. از آن‌ها 134 فایل در کپی محلی موجود بودند (133 تطبیق SHA و .gitignore که تنها در F01 تغییر کرده است)؛ 52 فایل Markdown تاریخی در کپی محلی موجود نبودند. کلیه این فایل‌ها در tree پایه GitHub محفوظ ماندند. بررسی کد، تست‌ها، فایل‌های deploy و مستندات جاری انجام شد. ادعای بررسی محتوای تمامی سوابق تاریخی نمی‌شود. کپی فاقد .git است؛ SHA مبنا از GitHub و تطبیق blobها تأیید شد.
- دامنه هدف پیشنهاد قبلی: bot.elvito.site؛ DNS، TLS، VPS، IP و دسترسی دامنه فعلاً بررسی زنده نشده‌اند. هیچ تغییر Git، سرویس، VPS، شبکه یا معامله انجام نشد.

## ۲. اجرای مجدد تست مبنا
محیط توسعه Linux، Python 3.12.16، وابستگی‌های requirements.txt؛ نه VPS مالک. ابزار run_offline_tests.py با seccomp ایجاد socket/socketpair را منع می‌کند، بنابراین تست به صرافی و RPC واقعی دسترسی ندارد.

```text
.venv/bin/python -B tools/run_offline_tests.py
Ran 351 tests in 14.908s
OK

.venv/bin/python -m pip check
No broken requirements found.
```

این نتیجه شامل رگرسیون CLI، جداسازی DEXها، کارکرد دو route متیس، تاریخچه، قفل، بازیابی، P&L، نقل‌قول و Telegram است. 350 تست موفق قبلی VPS و نمونه قیمت DEXها گزارش خود مالک است؛ نسخه d660cb5 هنوز در این فاز روی VPS مجدداً 351 تست نشده. گزارش مالک درباره استخر جدید Ubeswap: بلاک 86116523، 1000 CELO، خرید 43.711171752279541586 mcUSD و فروش 43.333554313590982603 mcUSD، Router و مقدار مشتق از ذخایر مطابق؛ این شواهد تاریخی‌اند، نه قیمت فعلی یا آزمون زنده مستقل.

## ۳. معماری فعلی (واقعیت کد)
| لایه | فایل/مسیر مرجع | یافته |
|---|---|---|
| ورودی نصب‌شده | deploy/metis-bot → metis_cli.py → owner_cli.py | CLI محلی؛ عملیات مالک تعاملی؛ marker نصب و مسیر legacy جدا؛ diagnostics lazy |
| مدیریت سرویس | metis_service.py، dex/netswap/service.py، dex/netswap/normal.py | فقط NetSwap سرویس ماندگار؛ Dry-Run دفتر مجازی و Normal مسیر واقعیِ مشروط به آمادگی و مالکیت؛ USDT و USDC دو route یک سرویس |
| scheduler قدیمی | main_bot.py، workers.py | مسیر legacy Simulation و reload؛ ثبت METIS؛ Normal از Worker legacy مجاز نیست |
| هسته | arbitrage.py، trade_execution.py، execution_model.py، settlement.py، balance_manager.py | قیمت‌گذاری، شروط سود/موجودی/انقضا، تصمیم و اجرای مرحله‌ای؛ منبع حقیقت، نه مرورگر |
| CEX | kucoin/{client,transport,worker,orders,execution}.py | Classic Spot، order book، fee و balance؛ در مسیر مدیریت‌شده فقط METIS-USDT؛ سایر DEXها هنوز مقایسه CEX ندارند |
| DEX peers | worker_diagnostics.py، dex/mmfinance/worker.py، dex/quickswap/client.py، dex/ubeswap/client.py، tools/check_*.py | یک quote به درخواست CLI؛ هیچ daemon، lifecycle، CEX، سفارش یا حساب معاملاتی مشترک برای این سه پیاده نشده |
| خواندن شبکه | rpc.py، network_read.py، config.py، kucoin/transport.py | HTTPS و allowlist read-only RPC، timeout/budget، IPv4، اعتبارسنجی پاسخ و بلاک؛ محافظ‌ها حفظ شوند |
| ثبت داده | execution_journal.py، dex/netswap/journal.py، paper_trading.py، logging_utils.py، simulation_reporting.py | SQLite واقعی/مجازی جدا، لاگ رویدادی و لاگ انسان‌خوان؛ فایل‌های legacy جدا |
| اعلان | notify_events.py، metis_telegram.py، telegram_store.py | همراه مستقل؛ Unix datagram و درخواست کنترلی هدف‌دار و زمان‌دار؛ queue محدود؛ منبع کامل تاریخچه نیست |
| نصب و امنیت OS | deploy/install.py، service_setup.py، deploy/*.service، deploy/*.socket، deploy/49-metis-telegram.rules | سرویس غیرroot، credential systemd، resume marker، کنترل نصب در حالت idle؛ هیچ وب سرور در پروژه نیست |

### ۳.۱. چهار Worker در فهرست مدیریتی
| شناسه پیشنهادی registry (پایدار) | شبکه / بازار | حالت‌های قابل ارائه پیش از F02 | نتیجه F02 |
|---|---|---|---|
| metis_netswap | 1088؛ METIS/m.USDT و METIS/m.USDC؛ KuCoin METIS-USDT | Dry-Run مدیریت‌شده؛ Normal در کد موجود ولی اجرای واقعی نیازمند مجوز جدا | حفظ هر دو route، lifecycle، قابلیت و وضعیت دقیق؛ هیچ فعال‌سازی خودکار Normal |
| cronos_mmfinance_v2 | 25؛ WCRO/USDC، 500 WCRO | diagnostic quote | سرویس مستقل read-only |
| polygon_quickswap_v2 | 137؛ ORBS/USDC.e، 10000 ORBS | diagnostic quote | سرویس مستقل read-only |
| celo_ubeswap_v2 | 42220؛ CELO/mcUSD، 1000 CELO | diagnostic quote | سرویس مستقل read-only |

read-only به‌معنی مشاهده قیمت است؛ با Dry-Run دارای معاملات مجازی و Normal دارای سفارش واقعی یکسان نیست. UI دکمه ناموجود را غیرفعال با دلیل روشن نشان دهد. برای DEX بدون CEX/دفتر معاملات، سود، موجودی معاملاتی و trade history ناموجود است، نه صفر. هیچ تبدیل USD خودکار یا تأیید پژوهشی توکن/آدرس در پنل طراحی نمی‌شود. بررسی‌های موجود موتور برای جلوگیری از quote نادرست باقی می‌مانند.

### ۳.۲. وضعیت و قفل‌های اجرایی
- `/etc/metis-bot/service.json` + `balances.json` + `journals.json` و marker `approved-mode`؛ `/var/lib/metis-bot/running` قصد ادامه پس از ریبوت. وضعیت mode ذخیره‌شده، process واقعی و intent سه مفهوم مستقل‌اند. `metis-resume.service` با هر دو marker و systemd عمل می‌کند.
- `dex/netswap/cli.edit`: قفل فایل، write temp، fsync، atomic replacement و validator. `operator_lock` برای کنترل، `service_ownership` برای نمونه سرویس، و `execution_ownership` قفل اختصاصی host-wide روی /run/bot-arbitrage/execution.lock (inode ثابت و مالکیت کنترل‌شده). NetSwap حتی هنگام Dry-Run از قفل میزبان استفاده می‌کند.
- نتیجه مهم: سه daemon فقط خواندنی نباید همان قفل اجرای مالی میزبان را بگیرند؛ قفل per-worker و منابع جدا داشته باشند، بدون signer/account/order port. قفل مالی موجود نباید ضعیف یا حذف شود. هر توسعه چند Worker معاملاتی آینده نیازمند قفل و تخصیص موجودی مشترک، جلوگیری از double-spend، recovery/settlement و تأیید جدید است.
- تغییر mode به تنهایی Start نمی‌کند؛ marker قبلی disarm می‌شود، journal unresolved مانع transition است؛ Stop/Restart باید مسیر توقف ایمن فعلی، wait و نتیجه تأییدشده را طی کنند. توقف اضطراری به معنی منع شروع کار جدید و تسویه/ثبت وضعیت در حد امکان است، نه SIGKILL یا تضمین برگشت سفارش. عملیات روی NetSwap با CLI و Telegram هم‌زمان serialize شود؛ peer failure روی دیگران اثر نگذارد.
- نصب‌کننده `deploy/install.py` عمداً وقتی idle بودن bot و companion/socket تأیید نیست متوقف می‌شود. از bypass یا توقف اجباری در پنل پرهیز می‌شود؛ F07 طراحی preflight، F09 بررسی واقعی مالک.

## ۴. مالکیت داده و کنترل secrets
| داده | منبع حقیقت موجود | رابط پیشنهادشده |
|---|---|---|
| config و intent | service.json، balances.json، running، approved-mode | validator مشترک + broker قفل‌دار، revision/hash، عدم فایل موازی مستقل |
| status | systemd ActiveState/SubState/PID/InvocationID و marker | خواندن محدود properties؛ UI observed_at، unknown در خطا |
| journal واقعی | journals.json → /var/lib/metis-bot/netswap.sqlite3 و kucoin.sqlite3؛ arb_trades/arb_actions/kucoin_orders و جدول‌های venue | خواندن read-only/transaction snapshot از طریق adapter، نه مهاجرت/ویرایش توسط وب؛ کیفیت P&L اصلی (exact/fill_vwap/unclassified) |
| موجودی مجازی و history | paper.sqlite3: paper_inventory، paper_initial_inventory، paper_trades | متمایز از real؛ عدم بازسازی ساختگی یا reset خودکار؛ snapshot سازگار |
| داده لحظه‌ای | خروجی quote و چرخه engine، notify_events و logger | projection ساخت‌یافته جدید per-worker با timestamp، TTL، seq، revision، read-only برای dashboard؛ در F04، نه scraping متن برای تصمیم مالی |
| لاگ | /var/lib/metis-bot/logs/METIS/{arbitrage_bot.log,trades.log,errors.log} و journal | allowlisted stream/tail/cursor؛ متن escape و sanitize؛ لاگ‌های تاریخی فاقد timestamp دقیق به‌عنوان نامعلوم |
| Telegram | /var/lib/metis-telegram/state.sqlite (state/queue/history) | projection محدود؛ queue ممکن است drop کند؛ مالک chat binding حفظ شود |
| مدیریت پنل (جدید) | فعلاً وجود ندارد | SQLite جدا برای user/session/audit/config revision/operation/metadata backup؛ journal مالی دست‌نخورده |
| اسرار | /etc/metis-bot/credentials، /etc/metis-telegram، credential systemd، readonly.env و legacy .env | فقط status/set-only، نه GET مقدار؛ secret broker و فایل محدود root؛ ترجیح ورود کلید خصوصی محلی از VPS؛ تغییر account نیازمند توقف، تطبیق UID/wallet با history و re-auth؛ هیچ secret در browser response، Git، log یا backup بدون حفاظت |

## ۵. معماری هدف (پیشنهاد، هنوز تصویب/پیاده نشده)
```text
Browser (13 panels)
  │ HTTPS + session/MFA (private access initially)
  ▼
Reverse proxy (Caddy proposed)  ── public DNS later
  ▼
Dashboard API (non-root) + compiled UI static
  ├─ read-only typed projections / logs / status / audit
  ├─ dashboard SQLite (only administrative data)
  └─ Unix socket, bounded typed protocol
       ▼
    small privileged allowlisted control broker
    ├─ shared CLI lifecycle + validation + existing locks
    ├─ systemd only registry units / safe state operations
    └─ secret store replacement, no secret return
       │
       ├─ existing NetSwap service → NetSwap + KuCoin + journals
       ├─ MMFinance read-only independent service → own RPC/snapshot
       ├─ QuickSwap read-only independent service → own RPC/snapshot
       └─ Ubeswap read-only independent service → own RPC/snapshot
Telegram companion remains independent.
```
- Web process runs as dedicated non-root account; API receives no arbitrary command, path, unit, raw RPC method, SQL or key. Broker is minimal; verify Unix peer UID, known worker IDs and operation types, safe path and ACL. Authorization and audit before/after, operation state accepted/running/succeeded/failed/unknown; confirmation bound to actor/target/revision/expiry. No shell, sudo ALL, arbitrary systemctl or shared root group. CLI and web use same validated library; maintain menu behavior.
- Every worker can run when browser, UI, DNS and proxy are down. Dashboard cannot block cycles; bounded async projection and failure/drop counters, backpressure and health; if telemetry missing mark stale, no execution decision based on UI.
- REST mutations are serialized and idempotent. Stream SSE only for read events, stable sequence cursor, reconnect/backfill, bounded replay and heartbeat; fallback polling snapshots. Store source timestamps UTC and show selected local timezone. Money/atomic amounts as decimal strings; decimals, unit, route, source, timestamp, expiry; no float for money. Unknown as null + reason.
- New Worker registration includes stable id, immutable network identity, config schema/version, capabilities, lifecycle adapter, snapshot and log definitions; no global manual if/else spaghetti or cross-DEX imports (test_dex_independence).
- Config registry model: schema field name/type/unit/default/range/secret/reload/owner scope/source + effective value. Priority compiled default < explicitly persisted global default where compatible < explicit per-worker < per-route supported override. Never override identity, mode approval, cap/guard, secret or network-specific field from global default silently. Each write validates merged config against engine, acquires shared lock, rejects stale revision, fsyncs temp + atomic rename, records old/new redacted diff, pending restart if needed, verifies applied revision. Rollback uses same path and checks, not restore old live journal. Current legacy sources remain authoritative until migration explicitly tested.
- Setup F01-F08 is local/isolated; access via SSH tunnel before deployment. Caddy HTTPS/public or VPN/allowlist/private access decision F09. No forwarding of raw management port, no internet exposure before full auth, MFA and recovery tested. Domain is for administrator access; it does not proxy data requests to exchanges. RPC/CEX calls remain originating from VPS.

### ۵.۱. تصمیم Q-F00-01 — فناوری (AUTH-01)
Python backend is already project language. Existing dependencies pinned: Python 3.12, eth-abi 5.2.0, pycryptodome 3.24.1, python-dotenv 1.2.4, eth-account 0.13.7, websocket-client 1.9.0, rlp 4.1.0, web3 7.14.1. No FastAPI, Node, React or HTTP application currently in requirements. No new dependency installed or pin selected here.
| گزینه | مزایا | هزینه/محدودیت |
|---|---|---|
| A (پیشنهاد) FastAPI/Python + React/TypeScript/Tailwind، REST + SSE، SQLite، systemd، Caddy پیشنهادی | UI 13-panel, typed components and schema forms, streaming, reuse Python adapters, static compiled build (no Node runtime on VPS needed) | frontend build, JS dependency lock, API auth and tests, larger maintenance surface |
| B FastAPI/Python + Jinja2/HTML/CSS/JavaScript، REST + SSE، SQLite، systemd، Caddy پیشنهادی | fewer new components, simpler deployment | more manual state/forms/stream handling as dashboard complexity grows |
Recommendation A because Configuration requires rich reusable forms and independent live panels. SSE replaces proposed WebSocket only for one-direction event streams; bidirectional commands via authenticated REST. Engine's existing exchange WebSocket unchanged. Final dependency versions, licenses, hashes/lockfiles and the install bundle will be reviewed in F01 before use; Caddy/TLS access path final in F09. Owner must explicitly approve A or specify B/other before F01. No need domain IP or keys at F00.

## ۶. قرارداد API اولیه (design v0, not implemented)
Prefix /api/v1; authenticated unless login; GET never starts/stops service, creates journal or writes lock files. Write endpoints require authorization, CSRF, revision/confirmation as appropriate; 401 unauthenticated, 403 forbidden, 409 conflict/unresolved/current state, 422 invalid schema, 429 rate limit, 503 unavailable. Redacted error code + safe message + correlation id. Lists use cursor/limit; CSV same ACL and formula injection defense. Operation endpoints may return 202 plus operation_id; success only after confirmed result.
| Panel | مسیرهای پیشنهادی | Contract/guards |
|---|---|---|
| P01 Dashboard | GET /overview | worker summary + latest observations, daily/cumulative only present authoritative data, separate modes; no calculated fake totals |
| P02 Worker Management | GET /workers, /workers/{id}; POST /workers/{id}/actions; GET /operations/{id} | capabilities, effective state, pid, uptime, errors, mode/reboot intent; action=start/safe_stop/restart/select_mode/emergency_stop; no arbitrary units; failed/unknown distinct |
| P03 Configuration | GET /config/schema, /config/{scope}, /config/{scope}/revisions; PATCH /config/{scope}; POST /config/{scope}/rollback | If-Match revision; data + effective source + applies/restart_required; Decimal strings; no private value; validation + safe restart policy |
| P04 Live Prices | GET /workers/{id}/quotes; GET /events?topics=quotes | block/hash, observed_at/expires_at, base/quote, amount, buy/sell totals and unit prices, reserves, fee coverage/network fee status, latency if recorded; raw engine comparison only |
| P05 Opportunities | GET /workers/{id}/opportunities; stream opportunities | engine decision/id, route, direction, size, costs, reason/status; absent CEX=no opportunity capability |
| P06 Live Logs | GET /workers/{id}/logs?cursor=...; GET /events?topics=logs; GET /workers/{id}/logs/export | sanitized structured messages, sequence, level, timestamp/null, filter, bounded chunks; no arbitrary path |
| P07 Balances | GET /balances?worker=...&mode=...; POST /balances/paper/initial | available/locked/reserve, asset/venue, observed_at; paper initial edit only stopped as existing CLI; no withdraw/transfer |
| P08 Trade History | GET /trades; GET /trades/{id}; GET /trades/export | authoritative journals; mode, ids, legs, tx/order references, quantities, P&L quality and incomplete state; cursor, mode filters |
| P10 Connections | GET /connections; PATCH /connections/{id}; POST /connections/{id}/probe | allowlisted endpoints; sanitized status, response latency, last block, rate limits, permission metadata if known; bounded read-only probe; no raw request |
| P11 Notifications | GET /notifications, /notifications/history; PATCH /notifications/settings; POST /notifications/test | owner private recipient, level/event filters, confirmed test; token write-only; companion status not guessed |
| P12 System Monitor | GET /system; GET /events?topics=system | actual sampled CPU/RAM/Disk/Network, uptime, clock, service state, DB/TLS status when available; no shell |
| P13 Updates & Backup | GET /updates, /backups; POST /updates/plan; POST /updates/{id}/apply; POST /backups; POST /backups/{id}/restore | verified immutable release/sha, offline tests, idle/lock/preflight, fresh backup, separate re-auth + explicit owner approval; no arbitrary git URL/command/backup path |
| P14 Security | POST /auth/login,/auth/logout,/auth/mfa; GET /sessions,/audit; DELETE /sessions/{id}; PUT /secrets/{id} | secure cookies, rate limit, TOTP/recovery design, revoke; audit redacted, no GET secret, re-auth and account-change checks, local private-key workflow preferred |
P09 has no route, API, job or separate data store. Shared SSE endpoint accepts only allowlisted topics and authorized IDs. No WebSocket command plane.

## ۷. مدل تهدید و پاسخ
| تهدید | کنترل لازم و آزمون |
|---|---|
| SSRF via RPC endpoint, redirects, DNS rebinding (existing https_rpc only syntax) | endpoint schema, approved HTTPS hosts/ports, block private/link-local/metadata addresses and rebinding, validate redirect/address for every dial or disable redirects, no raw RPC method, deadlines, redacted URL including key query; private RPC exception only separately configured allowlist |
| privilege escalation via unit/path/shell/SQL | fixed registry, broker allowlist + peer uid, path/permissions/symlink tests, parameterized SQL, read-only adapters; no arbitrary root API |
| CSRF, session fixation/theft, brute force | HttpOnly Secure SameSite cookies, CSRF token/origin, rotate session on login, idle+absolute expiry, revoke, rate limit, MFA and recovery, recent re-auth for high-risk |
| XSS through live logs, quotes and config | text rendering/escaping, no HTML injection, CSP, file/export CSV formula prevention, tests with malicious payload |
| credential leaks | never serialize secrets, no URL or exception secret in output, redaction regression with distinct sentinel, root credential + narrow transfer; backup encrypted or secrets excluded |
| mode replay, concurrent CLI/Telegram/API start or restart | shared locks, idempotency key, revision + expiry, invocation-target checks, stop-drain + journal reconciliation, explicit Normal approval, test concurrent races |
| data stale/missing and false P&L | timestamp/expiry/quality labels, null/unknown, monotonic seq, bounded replay, failure counters; no secondary economic verification and no UI-generated order |
| worker coupling / outage / resource exhaustion | per-worker isolation, independent RPC + state dirs, quotas, bounded queues/timeouts, no global lock for read-only; dashboard outage has no impact on engine |
| destructive update or backup/restore | stage verified commit, offline suite, idle services incl companion socket, backup consistency incl SQLite WAL, fsync+checksum+encryption as appropriate, restore drill and rollback; never overwrite active journal |
| public admin exposure/network misconfiguration | initially localhost/SSH tunnel; F09 choose TLS/private route with firewall/allowlist, secure headers, no direct API listener exposed, health not full config |
| supply chain | pinned dependencies, reproducible build lockfile, inspect version/source changes, offline tests; no arbitrary repo/install command |
| audit tampering | agent metadata append-only application projection, restricted permissions, sequence/correlation, backup and rotation; record attempt/result without secret or signed transaction |

## ۸. نقشه مسیر و ماتریس پذیرش
| Gate | آزمون‌های لازم قبل از PASS | شواهد فعلی / مرحله اجرا |
|---|---|---|
| F00 | SHA/PR/AAF, code/config inventory, offline suite, contract + threats, open decisions | 351 passed + pip check; reports complete; REVIEW for AUTH-01 |
| F01 | branch from exact SHA, 13 routes (no Analytics), auth/unauth/CSRF, API baseline, no trading calls, clean dependency locks, CLI regression | proposed only; no branch yet |
| F02 | per-worker start/stop/restart, reboot intent, duplicate launch, concurrent CLI/Telegram, journal unsettled, optional diagnostics failure isolation, read-only RPC allowlist, no signer/order imports or calls | existing tests test_worker_coordination, test_dex_independence, test_worker_diagnostics_cli, test_metis_service, test_final_setup, test_cli_status; add daemon tests |
| F03 | all register fields map to engine/schema or explicit policy-lock; invalid Decimal/precision/range, revision conflict, atomic crash, rollback, secrets redaction, hot/restart correctness, schedule independence | test_netswap, test_cli_normal, test_metis_dual_pair, new schema/broker tests |
| F04 | compare typed quote with existing worker/fixtures, exact fee/reserves, failure/no quote, expired, SSE disconnect/reconnect, log redaction/flood, read-only probes/SSRF | test_mmfinance, test_quickswap, test_ubeswap, test_read_transport, new SSE tests |
| F05 | real/paper ledger read parity, missing fields/null, exact decimal, trade partial/failure, quality, CSV safety, no peer synthetic CEX/trades | test_normal_pnl, test_trade_execution, test_balance_reporting, test_arbitrage_simulation, test_simulation_reporting |
| F06 | owner notification, mock delivery/retry isolation, resource sample validity, disk full and queue bound | test_telegram + new monitoring tests |
| F07 | incompatible/busy/unknown idle fail closed, staging integrity, backup restore/recovery with WAL, rollback, no arbitrary commands, preserved histories | test_final_setup, test_final_integration + new update dry-run |
| F08 | auth/MFA/session revoked, CSRF/XSS/SSRF/rate-limit, secret sentinel, broker privilege tests, mobile/desktop accessibility, full offline 351+ tests and new tests, pip check; static UI build checks | future; no live orders |
| F09 | owner explicitly approves deploy, clean SHA, VPS full offline test, safe stop, backup, DNS/TLS/firewall/HTTPS/auth, individual read-only checks and NetSwap Dry-Run UAT, rollback drill | user reports earlier live diagnostics; no new VPS access now; no Normal activation |

Every later phase: exact diff, new tests + baseline regression, documented evidence, expected negative paths, no silent failure, owner gate if missing decision. Mock transport, temp state and offline runner for financial operations. Owner runs any live checks with commands appropriate to actual service state. Never request secret keys in chat.

## ۹. برنامه F01 (فقط پس از تأیید)
1. Re-read GitHub head/ref and AAF revision; create `feature/web-admin-dashboard` from d660cb53…; record baseline and F00 docs in project/evidence with config register. Do not merge PR #22.
2. Adopt explicitly approved technology; lock frontend/backend dependencies and build, minimal nonroot web process (not installed on production). Create proposed directories `web/backend/`, `web/frontend/`, `web/contracts/`, `tests/web/`, deploy service templates, project/evidence records; review actual layout at implementation.
3. Build 13-route navigation and backend health/auth/session/audit baseline with disabled capability controls. No fake live financial figures, no RPC calls or server-side order controls.
4. Offline tests, static build/lint, security regression and handoff. No VPS/DNS/production until F09.

## ۱۰. نتیجه F00
تحلیل و مستندات فنی انجام شد؛ معیار تست مبنا برقرار است. وضعیت REVIEW تا انتخاب صریح گزینه فناوری Q-F00-01 و پذیرش محدوده؛ F01 هنوز شروع نشده است. گزارش و register به عنوان تحویل قابل بررسی مالک ذخیره می‌شوند؛ هیچ commit یا PR جدید در این فاز ایجاد نشده است. همه مسیرها، APIها، broker و سرویس‌های جدید در این سند طرح پیشنهادی هستند و قابلیت موجود محسوب نمی‌شوند. موارد باز F03: شکاف تنظیمات hardcoded، محافظ‌های غیرقابل خاموش کردن و کنترل secret؛ F09: نسخه واقعی VPS/idle/DNS/TLS/access.

## ۱۱. تصمیم مالک (پس از گزارش اولیه)
مالک در 2026-12-23 پیشنهاد فناوری A را پذیرفت و اختیار توسعه و پیاده‌سازی
الزامات را واگذار کرد. AUTH-01 رفع شد، F00 نتیجه PASS گرفت. شاخه
feature/web-admin-dashboard از d660cb53d49c005a7c5f98b794df4cabba25a45e ساخته شد.
کارهای حساس تولید/DNS و آزمون زنده واقعی به مرحله مناسب و اطلاعات مالک موکول می‌شوند.
