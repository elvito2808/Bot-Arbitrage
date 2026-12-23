# F00 — Configuration Register
Bot-Arbitrage @ d660cb53d49c005a7c5f98b794df4cabba25a45e | 2026-12-23 | پیش‌نویس فنی برای F03

این فهرست بین تنظیمات واقعی و پارامترهای نیازمند توسعه تمایز می‌گذارد. مقادیر زیر پیش‌فرض کد یا نمونه‌اند؛ تنظیمات واقعی، حساب‌ها، کلیدها و فایل‌های VPS خوانده نشده‌اند. هیچ پارامتری صرفاً با اضافه کردن فیلد در UI قابل تنظیم نمی‌شود.

## ۱. کلید دسته‌بندی
- **M**: فیلد فعلی فایل مدیریت‌شده `/etc/metis-bot/service.json` (همه فیلدها لزوماً ورودی منوی CLI نیستند).
- **L**: legacy CLI / env / مستقل؛ باید مدیریت منبع و مهاجرت روشن شود.
- **C**: ثابت/تنظیم در Python، در F03 نیاز به schema و اتصال واقعی به adapter؛ نه تنظیم زنده فعلی.
- **P**: محافظ یا هویت ثابت؛ در UI قابل مشاهده با دلیل policy-lock. تغییر نیازمند عملیات کنترل‌شده، بررسی اثر و در صورت لزوم تغییر کد/تأیید مالک است.
- **S**: حساس یا محرمانه؛ فقط وضعیت و عمل replace، مقدار به UI برنگردد.
- **N**: طراحی جدید، فعلاً در مخزن موجود نیست.
- اعمال: **cycle** = reload در مرز چرخه توسط منطق فعلی، نه تضمین فوری؛ **stop** = توقف ایمن و validation/تأیید پیش از اعمال؛ **restart** = ساختن client/service جدید با config تأییدشده؛ **fixed** = تغییر خارج از فیلد عادی؛ **new** = رفتار پیشنهادی باید تست شود.
- تمام monetary values در JSON به شکل رشته Decimal، اعداد atomic به شکل رشته در API؛ precision/cap/range طبق engine. واحدها به‌صورت صریح؛ 1 basis point برابر 0.01% است. هیچ استنباطی از ارزش دلار توکن صورت نگیرد.

## ۲. NetSwap — تنظیمات managed worker
منبع: `dex/netswap/config.py:Settings`؛ parser `dex/netswap/service.py:config`؛ نمونه `examples/metis-service.json`؛ editor `dex/netswap/cli.py:edit`؛ `metis_service.py` و `dex/netswap/normal.py`. در Normal مسیر اجرا و admission جداگانه تست شود؛ cycle reload فقط در محدوده پشتیبانی موجود، حالت تغییر نمی‌کند.

| کلید | نوع، واحد، پیش‌فرض | دامنه / قید کنونی | دسته؛ اعمال |
|---|---|---|---|
| mode | enum، Dry-Run در مثال | Dry-Run یا Normal؛ باید explicit Start و approved-mode؛ تاریخچه حل‌نشده مانع | M/P؛ stop + re-auth/explicit approval |
| amount | Decimal METIS، 50 | >0، 18 رقم اعشار، atomic < 2^112 | M؛ cycle |
| profit_threshold | Decimal stable، 0.15 | ≥0، precision6، atomic < 2^63 | M؛ cycle |
| enabled | bool، true | bool دقیق؛ وضعیت process نیست | M؛ cycle |
| interval | int seconds، 5 | >0 | M؛ cycle |
| retry_interval | int seconds، 5 | ≥1 | M؛ cycle |
| quote_validity | int seconds، 10 | >0؛ engine expiry حفظ شود | M؛ cycle |
| liquidity_interval | int seconds، 300 | >0 | M؛ cycle |
| balance_interval | int seconds، 1800 | >0؛ مشترک در CEX managed | M؛ cycle |
| gas_multiplier | int، 2 | ≥1 | M؛ cycle/تست readiness |
| max_attempts | int، 2 | فقط 1 یا 2 | M؛ cycle/تست execution |
| deadline | int seconds، 30 | >0 | M؛ cycle |
| receipt_timeout | int seconds، 30 | >0 | M؛ cycle؛ بدون قطع settlement |
| slippage_bps | int bps، 1 | 0..9999؛ حفاظت execution باقی بماند | M؛ cycle |
| fee_cap | Decimal METIS، 0.01 | >0؛ رشته decimal، precision18 و atomic <2^112 | M؛ cycle |
| max_loss | Decimal stable، 0.15 | ≥0؛ precision6 و atomic <2^63 | M؛ cycle؛ سیاست زیان واقعی محفوظ |
| second_leg_retries | int؛ Settings=3؛ managed **0** | core 0..3؛ parser managed هر ورودی legacy را به 0 تبدیل می‌کند | M/P؛ fixed effective 0 |
| allowance_cap | Decimal stable، 5000 | ≥0، precision6 و atomic <2^63؛ در service.json پذیرفته نمی‌شود | C؛ توسعه F03 + stop؛ عدم bypass allowance |
| reserve | Decimal METIS، 1 | ≥0، precision18 و atomic <2^112؛ در service.json غیرمجاز | C؛ F03 + stop؛ گس ذخیره |
| log_level | enum INFO یا DEBUG، INFO | در Settings موجود، service.json رد می‌کند؛ logger managed باید واقعاً اثر بگیرد | C/L؛ F03، apply/restart طبق implementation |
| usdc | optional object؛ در مثال فعال | null/absent = route دوم موجود نیست؛ فقط enabled, amount, profit_threshold | M؛ ساختار stop/reconfigure؛ سه مقدار cycle |
| usdc.enabled | bool، true (اگر object موجود) | bool دقیق؛ parent service همچنان واحد است | M؛ cycle |
| usdc.amount | Decimal METIS، 50 | همان amount | M؛ cycle |
| usdc.profit_threshold | Decimal m.USDC، 0.15 | همان profit_threshold | M؛ cycle |

فیلدهای زمان، gas و execution بین دو route مشترک‌اند؛ inheritance در parser با replace(base,...). F03 برای اختصاصی کردن تنظیمات بیشتر باید engine و validation/consistency را توسعه و تست کند؛ فعلاً ادعای per-route override فراتر از سه فیلد بالا ممنوع. در صورت خارج شدن از mode مورد تأیید، service باید متوقف شود؛ API به تغییر مستقیم marker اجازه نمی‌دهد. در legacy `examples/metis.json` mode=Simulation، interval=10، amount=50، threshold=.15، enabled=true، log_level=INFO، max_loss=.15، second_leg_retries=3؛ `workers.RELOADABLE` و reload_values منبع behavior آن مسیرند، نه managed. UI نباید این دو فایل را یکسان فرض کند.

## ۳. تنظیمات شبکه، بازار و قرارداد (public, nonsecret)
تمام EVM addressها قالب 0x + 40 hex و نرمال‌سازی؛ hash به قالب دقیق 32 bytes. بررسی نحوی در UI و validation عملیاتی موتور حفظ شود؛ بررسی پژوهشی هویت/ارزش واقعی قرارداد وظیفه پنل نیست. تغییر network identity معمولاً Worker جدید یا schema-controlled reconfiguration در توقف، نه تغییر فوری chain ID در حال اجرا.

| Worker/کلید | مقدار در SHA مبنا | نوع/محدوده/منبع | دسته و اعمال |
|---|---|---|---|
| NetSwap CHAIN_ID, scales | 1088؛ native 18، stable 6 | int مثبت، ثابت `dex/netswap/config.py` | P؛ fixed |
| NetSwap DEFAULT_RPC | https://andromeda.metis.io/?owner=1088 | HTTPS، `metis_endpoint()` | L/S اگر URL خصوصی؛ restart |
| NetSwap ROUTER | 0x1e876cce41b7b844fde09e38fa1cf00f213bff56 | EVM address | C/P؛ stop + validated deployment |
| FACTORY | 0x70f51d68d16e8f9e418441280342bd43ac9dff9f | EVM address | C/P؛ stop |
| METIS | 0xdeaddeaddeaddeaddeaddeaddeaddeaddead0000 | token address | C/P؛ stop |
| M_USDT | 0xbb06dca3ae6887fabf931640f67cab3e3a16f4dc | token address | C/P؛ stop |
| PAIR | 0x3d60afecf67e6ba950b499137a72478b2ca7c5a1 | default pair; Deployment permits pinned alternative | C/P؛ stop |
| M_USDC | 0xea32a96608495e54156ae48931a7c20f0dcc1a21 | token address | C/P؛ stop |
| USDC_PAIR | 0x5ae3ee7fbb3cb28c17e7adc3a6ae605ae2465091 | EVM address | C/P؛ stop |
| GAS_PRICE_ORACLE | 0x420000000000000000000000000000000000000f | EVM address | P؛ fixed |
| SHANGHAI_BLOCK | 18118000 | integer chain protocol identity | P؛ fixed |
| Deployment.pair | optional manifest through METIS_DEPLOYMENT_FILE، not default override | nonzero distinct address | L/P؛ stop |
| Deployment.router_hash/factory_hash/pair_hash/metis_hash/stable_hash | no supplied default; manifest | each lowercase 0x + 64 hex; no arbitrary bypass | L/P؛ stop |
| Deployment.usdc_pair_hash/usdc_token_hash | null or both present | both 32-byte lowercase hex together | L/P؛ stop |

### MMFinance / Cronos
منبع `dex/mmfinance/config.py`، `dex/mmfinance/worker.py`. Pair قابل ساخت در Python، نه در فایل managed. Quote fees از قرارداد خوانده می‌شوند؛ مقدار نمونه 17bps نباید ثابت یا editable fee override شود.

| کلید | مقدار | نوع / دامنه | دسته؛ اعمال |
|---|---|---|---|
| WORKER_ID/CHAIN_ID | cronos_mmfinance_v2 / 25 | stable id/int | P |
| RPC_URL / CRONOS_RPC_URL | https://evm.cronos.com | env override HTTPS؛ URL حساس در صورت token | L/S؛ restart |
| ROUTER | 0x145677fc4d9b8f19b5d56d1820c48e0443049a30 | EVM | C/P؛ stop |
| FACTORY | 0xd590cc180601aecd6eeadd9b7f2b7611519544f4 | EVM | C/P؛ stop |
| INIT_HASH | 7ae6954210575e79ea2402d23bc6a59c4146a6e6296118aa8b99c747afec8acf | bytes32 | P؛ fixed or qualified deployment |
| Pair.base/quote | 0x5c7f8a570d578ed84e63fdfa7b1ee72deae1ae23 / 0xc21223249ca28397b4b6541dffaecc539bff0c59 | distinct nonzero EVM | C؛ stop |
| Pair.pool | 0xa68466208f1a3eb21650320d2520ee8eba5ba623 | distinct same set, CREATE2 guard | C؛ stop |
| Pair.base_symbol/quote_symbol | WCRO / USDC | string labels (not valuation) | C؛ restart/new |
| Pair.base_decimals/quote_decimals | 18 / 6 | int 0..255; compare actual contract | C؛ stop |
| Pair.amount_atomic | 500000000000000000000 | integer >0 and <2^112; display 500 WCRO | C؛ cycle/new |
| Pair.enabled | true | bool | C؛ cycle/new |
| VALIDITY | 10 seconds | constant; positive int proposed | C؛ reconfigure/new |
| DEADLINE | 30 seconds | constant; no order in F02 | C/P؛ only if actual code use |
| SLIPPAGE_BPS | 1 | constant; no real slippage order gate in read-only | C/P؛ only if actual code use |
| fee, reward_contract, runtime_keccak | on-chain values, not defaults | read-only observation, never fake override | P |
| MMFINANCE_PUBLIC_ADDRESS | optional env standalone only | public address, protected account context; diagnostics explicitly account=None | L/P؛ read-only peer must never load signer/account |

### QuickSwap / Polygon
منبع `dex/quickswap/config.py`، `dex/quickswap/client.py`. Pair و RPC پیش‌فرض ثابت در constructor؛ تغییر Pair نیازمند refactor واقعی و test.

| کلید | مقدار | نوع / دامنه | دسته؛ اعمال |
|---|---|---|---|
| WORKER_ID/CHAIN_ID | polygon_quickswap_v2 / 137 | stable identity | P |
| NATIVE/NATIVE_DECIMALS | POL / 18 | network metadata | P |
| RPC_URL | https://polygon-bor-rpc.publicnode.com | constant HTTPS؛ constructor injection در test موجود | C/S if private؛ restart |
| ROUTER | 0xa5e0829caced8ffdd4de3c43696c57f7d7a678ff | EVM | C/P؛ stop |
| FACTORY | 0x5757371414417b8c6caad45baef941abc7d3ab32 | EVM | C/P؛ stop |
| INIT_HASH | 96e8ac4277198ff8b6f785478aa9a39f403cb768dd02cbee326c3e7da348845f | bytes32 hex | P |
| PRAGUE_BLOCK / RIO_BLOCK | 73440256 / 77414656 | protocol block number | P |
| RIO_COINBASE | 0x7ee41d8a25641000661b1ef5e6ae8a00400466b0 | protocol address | P |
| Pair.base / quote | 0x614389eaae0a6821dc49062d56bda3d9d45fa2ff / 0x2791bca1f2de4661ed88a30c99a7a9449aa84174 | EVM, ORBS/USDC.e | C؛ stop |
| Pair.pool | 0xb2b6d423e535b57aad06e9866803b95fb66152ea | EVM, CREATE2/pair validation | C؛ stop |
| Pair.base_decimals/quote_decimals | 18 / 6 | int, contract equality; schema validate | C؛ stop |
| Pair.amount | 10000000000000000000000 atomic (10000 ORBS) | positive int, liquidity and reserve checks | C؛ cycle/new |
| VALIDITY / DEADLINE / SLIPPAGE_BPS | 10s / 30s / 1bps | code constants; only exposed where operative | C/P؛ new |
| Pool fee | 0.30% | pinned V2 formula + same-block router match; not arbitrary override | P |
| Pair labels | ORBS / USDC.e (tool display) | strings; schema needed | C؛ new |

### Ubeswap / Celo
منبع `dex/ubeswap/config.py`، `dex/ubeswap/client.py`. Pair instance accepted; decimals from chain, not configured constants. Correct replacement pool already in d660cb5.

| کلید | مقدار | نوع / دامنه | دسته؛ اعمال |
|---|---|---|---|
| WORKER_ID/CHAIN_ID | celo_ubeswap_v2 / 42220 | stable identity | P |
| RPC_URL | https://forno.celo.org | HTTPS override via celo_endpoint/local TOML | L/S if private؛ restart |
| ROUTER | 0xe3d8bd6aed4f159bc8000a9cd47cffdb95f96121 | EVM | C/P؛ stop |
| FACTORY | 0x62d5b84be28a183abb507e125b384122d2c25fae | EVM | C/P؛ stop |
| INIT_HASH | b3b8ff62960acea3a88039ebcf80699f15786f1b17cebd82802f7375827a339c | bytes32 hex | P |
| Pair.base/quote | 0x471ece3750da237f93b8e339c536989b8978a438 / 0x918146359264c492bd6934071c6bd31c854edbc3 | distinct valid EVM | C؛ stop |
| Pair.pool | 0xb460f9ae1fea4f77107146c1960bb1c978118816 | EVM | C؛ stop |
| Pair.base_symbol/quote_symbol | CELO / mcUSD | nonempty string | C؛ restart/new |
| Pair.amount | Decimal 1000 CELO | finite, >0, atomic conversion precision + reserve check | C؛ cycle/new |
| token decimals | read from chain; owner example 18/18 | observed int; not invented | P |
| VALIDITY / DEADLINE / SLIPPAGE_BPS | 10s / 30s / 1bps | code constants; only operative where consumed | C/P؛ new |
| Pool fee | 0.30% | pinned V2 formula + router match | P |

سه peer هنوز interval/retry/enabled service، CEX، paper capital، gas budget for trade، log retention مستقل و mode Normal ندارند (MMFinance Pair.enabled صرفاً پارامتر Pair). کلیه این پارامترهای اجرایی جدید N محسوب می‌شوند؛ F02 فقط scheduler read-only و F03 config آن، نه enabling orders. برای فیلدهای غیرعملیاتی deadline/slippage توضیح عدم اثر فعلی لازم است.

## ۴. KuCoin
منبع `kucoin/config.py:Settings`، `kucoin/client.py`، `kucoin/transport.py`، `main_bot.py:_market`، `metis_service.py` و normal path. همه این تنظیمات در Python defaults هستند مگر override ذکرشده؛ managed UI کنونی فیلد اختصاصی ندارد.

| کلید | نوع/مقدار | دامنه / واحد | دسته؛ اعمال |
|---|---|---|---|
| fee | Decimal 0.001 | fraction 0≤x<1؛ 0.1% | C؛ restart/validate |
| slippage | Decimal 0.0001 | fraction 0≤x<1؛ 0.01% | C؛ restart/validate |
| freshness | int 5، managed override 10 | seconds >0 | C/P؛ actual effective value; restart |
| interval | int 10 | seconds >0 | C؛ restart |
| balance_interval | int 300، managed inherits NetSwap 1800 default | seconds >0 | M/C؛ cycle as shared setting |
| receipt_timeout | int 30 | seconds >0 | C؛ safe restart |
| timeout | int 5 | seconds >0 | C؛ restart |
| ipv4 | bool true | exact bool | C؛ restart |
| SYMBOLS | METIS-USDT: Decimal 50 | spot symbols and volumes; route quantities supplied by engine | C/P؛ only metis, new market requires adapter |
| TOPIC | /spotMarket/level2Depth50: | depth50 fixed | P |
| API_HOST / WS_HOST | api.kucoin.com / ws-api-spot.kucoin.com | exchange identity and credential destination | P؛ no browser arbitrary CEX host |
| api key version | "3" managed; legacy KUCOIN_API_KEY_VERSION | string; managed Classic v3 required | S/P؛ stop, account validation |
| UID / key / secret / passphrase | no defaults | positive digit UID, credentials valid; account match and spot permission | S؛ stop/re-auth; no disclosure |

Fee policy, symbol precision/limits/availability and balances retrieved by authenticated exchange API remain observed data. Never make arbitrary fee override silently bypass engine fee/precision rules. Do not send withdrawals or transfers; do not attach CEX keys to the three peer services.

## ۵. General, RPC, legacy inputs, credentials and persistence
| کلید/منبع واقعی | نوع/پیش‌فرض/قید | حساسیت و مصرف | دسته؛ تغییر |
|---|---|---|---|
| rpc.local.toml [rpc].metis / [rpc].celo | absent → per-network default; HTTPS URL nonempty host/no fragment, nonempty [rpc] missing target raises error | URL may contain credentials; `config.rpc_endpoint`, respective constructors | L/S؛ restart; schema migrate + SSRF checks |
| CRONOS_RPC_URL | optional HTTPS env | MMFinance diagnostic | L/S؛ restart |
| ReadOnlyRpc timeout / ipv4 | 5s / true | `rpc.py` transport, TLS and allowed methods; timeout >0 proposed | C؛ restart |
| read_budget | per-call budget; managed example 5s | `network_read.py`, cancel/stop-aware; not generic override of every caller | P/C؛ preserve bounded stop |
| METIS_ACCOUNT_ADDRESS | optional EVM address legacy; assigned from managed account on Normal | public address but account-specific; Dry-Run syntactic zero recipient, no signer | L/S؛ stop |
| METIS_DEPLOYMENT_FILE | optional local JSON path | runtime pins; no arbitrary browser paths, registry-managed resource | L/P؛ stop |
| METIS_PRIVATE_KEY | legacy env, no default | high sensitivity, signing; managed credential profile primary | S؛ local replacement only, stop |
| KUCOIN_API_KEY/SECRET/PASSPHRASE/KEY_VERSION | optional legacy env; version default 3 | high sensitivity, `kucoin.transport.Credentials` | L/S؛ stop |
| account profile | systemd CREDENTIALS_DIRECTORY/account_profile; key, uid, kucoin object, version default 3 | `owner_cli`, `service_setup`; root-only credential store | S؛ stop, reconcile pending journal wallet/UID, validate |
| Telegram profile | token/chat/user; positive matching private owner/chat IDs, token syntax | root secret + companion load credential | S؛ controlled companion reconfigure, owner matching |
| OWNER_USER_ID, OWNER_CHAT_ID | legacy owner env ints | `metis_telegram.py`, private chat binding | S؛ restart companion |
| METIS_MANAGED, METIS_NOTIFY, CREDENTIALS_DIRECTORY, INVOCATION_ID, PYTHONDONTWRITEBYTECODE | OS service/runtime flags | never ordinary web editable; identity-bound control | P |
| balances.json | initial paper balance for NetSwap METIS,m.USDT,m.USDC and KuCoin METIS,USDT; example all zero; nonnegative correct precision | `paper_trading.read_balances` and ledger; not real balance; safe edit stopped | M؛ stop |
| journals.json | mapping netswap,kucoin to SQLite paths; installation creates/validates; no arbitrary path | `service_setup.provision`; never reset/reassign history | P |
| running / approved-mode | intent marker and explicitly armed mode; no default live intent | operation outcomes only, not text field | P/control |
| metis_service --config / --state | fixed paths /etc/metis-bot/service.json, /var/lib/metis-bot | alternate paths mainly development/test; no browser filesystem access | L/P |
| main_bot --metis-settings / --metis-only / --integrated / --integrated-metis | legacy switches; mutually exclusive selection | legacy Simulation, not service backend management | L/P |
| main_bot --kucoin-balances | false by default; integrated only | legacy balance permission read-only | L/S |
| main_bot --simulation-report-dir / --paper-balances / --paper-fee-samples / --paper-reset-balances | opt-in legacy paths and reset flag, constraints in argparse | separate simulation reports; reset only explicit, never real | L/P |
| kucoin.__main__ --metis-settings / --balances | optional legacy CLI switches | diagnostics, not raw user-supplied path from UI | L/P |
| legacy scheduler shutdown_timeout | 15s default `main_bot.run_workers` | bounded worker join, not force kill | C/P |

## ۶. OS و logging/notifications
| Field | Current source and value | Proposed panel control |
|---|---|---|
| Unit identity / users / paths | deploy/metis-bot.service: metis-bot.service, metis-bot user/group, /opt/metis-bot, StateDirectory=metis-bot; peer units not existing | P; fixed allowlist, no arbitrary systemd unit |
| restart policy | Restart=on-failure, RestartSec=5s, StartLimitIntervalSec=0 | C/P; bounded policy changes via staged install only; preserve safe Stop/intent |
| stop timeout | TimeoutStopSec=120s | P; no force cut settlement; staged policy only |
| file access | StateDirectoryMode=0750, UMask=0077, ProtectSystem=strict, NoNewPrivileges, capability bounding, protects home/kernel/cgroups | P; hardening non-editable ordinary config |
| resume | deploy/metis-resume.service requires both running and approved-mode | P02 toggle through verified intent operation, not direct file write |
| log level / location | worker_logging default INFO, worker dir logs/<id>; managed logs/METIS in state | level C; path P |
| general log rotation | UTC midnight, backupCount=7 | C; new retention integer+bounded disk policy, restart after validation |
| trades/errors rotation | RotatingFileHandler maxBytes=50*1024², backupCount=0 | C; maxBytes alone with backupCount=0 is not a guaranteed disk cap; F06/F07 safe retention and disk alert, never silently delete journals |
| Telegram socket/request | /run/metis-events.sock; /run/metis-telegram/request; /run/bot-arbitrage/request; credential-checked Unix messages | P; owner binding + invocation expiry, no arbitrary path |
| event queue | notify_events bounded queue (1000); forwarding failure can drop event | C/P; expose telemetry health, not decision input |
| Telegram command confirmation | 60s; log count 1–100 default20; request expiration and bounded poll/retry | P/C; `metis_telegram.py`; settings only if implemented and bounded |
| Telegram notification event levels / types | emitted by engine and fixed companion reporting logic | N; schema per event class, critical execution signals never silently suppressed |
| Host network / CPU / disk / uptime / time | OS observation, no settings now | P12 read-only samples; N sample interval/retention with limits |

## ۷. New management settings to design (not presently supported)
| Scope / fields | Proposed default and validation | Lifecycle |
|---|---|---|
| Global observation defaults | peer interval (recommend 5s initial, verify RPC rate limits), retry interval (5s initial), quote validity from adapter (10s), enabled and per-worker overrides; positive bounded integers; no global Normal switch | N؛ F02/F03 cycle safe; owner can tune |
| Per-worker connection | primary URL, optional approved backup URLs, timeout/retry/backoff, rate-limit budget, IPv4 if supported; allowlist + actual client integration and sanitized URL | N/C؛ F03/F04, restart; no auto-failover claim until implemented |
| Peer pair schema | base/quote/pool, display symbol, decimals if actually configurable, amount, protocol fields policy protected; one independent worker profile, identity changes stopped + confirm | N/C؛ F03; strict engine validation, no human research |
| Dashboard | local bind, stream heartbeat/backfill, request limits, log page/retention, timezone (display), stale thresholds respecting worker expiry | N؛ F01/F04; server-only config, no disabling auth |
| Notifications | enabled events and severity, target owner, history limits/test send; no seed tokens | N؛ F06 |
| Monitoring | sample interval, warning thresholds CPU/RAM/Disk, log retention safeguards | N؛ F06 |
| Backup/update | trusted release source, immutable SHA, archive retention/count/size, encrypted storage selection, restore workflow | N؛ F07; policy-controlled paths |
| Security | session idle/absolute timeout, MFA, login limits, recovery, IP allowlist optional, audit retention, CSRF/cookie policy; secure defaults and bounded ranges to define in F01/F08 | N/P؛ protect auth from self-lockout and unsafe weakening |
| CEX connections for other DEX | absent; no invented exchange symbol/fees/Normal, no new orders | distinct future adapter and authorization |

## ۸. F03 acceptance checklist
- [ ] Every listed row has schema mapping or explicit fixed/read-only/pending label, source and effective value; no fictitious control. Any newly added code settings discovered by diff added to register.
- [ ] Validation preserves precision, range, enum, constraints, route scope; invalid JSON, NaN, overflow, unknown fields rejected, no secret echo.
- [ ] Classify apply=cycle/restart/stop/fixed, verify consumer receives actual change, show configured vs effective revision, no unintended resume or partial write.
- [ ] Version comparison and atomic save under existing CLI locks, stale revision rejection, conflict/rollback recovery, permission/fsync tests.
- [ ] Dedicated RPC address policy and redacted tests, no cross-worker RPC/client dependency, no order calls by read-only peers.
- [ ] Secret write-only with local key workflow, account continuity and no logs/GET/exposure; preserve current safeguards.
- [ ] UI displays unit and effective data, missing as unavailable, no independent USD/token verification; whole 351+ test suite and new schema cases pass.

F00 result: inventory is a baseline register of application/operator settings, deployment inputs and relevant guards. Low-level algorithm constants/ABI details are not user settings and cannot be indiscriminately converted into editable values. F03 must reconcile this register with the actual new runtime/schema and record any additions. Actual VPS overrides are not known until later authorized deployment checks.
