# REMOVE-SAUCERSWAP-001

`elvito2808/Bot-Arbitrage` · `refactor/remove-saucerswap` → `main`

مالک پروژه دستور حذف کامل SaucerSwap، Hedera و HBAR را صادر کرد. این تصمیم و قانون DEX-INDEPENDENCE-001 بر تمام برنامه‌ها و تصمیم‌های متعارض قبلی مقدم‌اند. تنها DEX فعال NetSwap است. اسناد مأموریت‌های گذشته و شواهد تحویل‌های قبلی برای سابقه حفظ می‌شوند.

- **وضعیت** — پیاده‌سازی و آزمون آفلاین انجام شد. بررسی مستقل Agent 0 و تأیید مالک باز است. Normal غیرفعال است.
- **مبنا** — `b00069ffa4429d60ffd9fabbe381d562a234fff5` روی `main`. تفاوت آن با نسخهٔ پذیرفته‌شدهٔ `86db6258262cb2e945e87b22443304817f1d754c` محدود به README و ROADMAP بود.
- **نتیجه** — پیش از تغییر ۲۳۰ از ۲۳۰ و پس از تغییر ۱۹۳ از ۱۹۳ آزمون با منع سوکت گذشت. ۴۳ سناریوی اختصاصی حذف و ۶ آزمون پذیرش اضافه شد. بازپخش یکسان دو معاملهٔ فرضی روی هر دو نسخه سود 28.654244 USDT داد. قیمت‌ها، هزینه‌ها، موجودی نهایی و متن گزارش یکسان بودند.
- **زیرساخت** — `config.py` برای address، https_rpc و خواندن فایل محلی، `network_read.py` برای RpcError و TransportError، `rpc.py` برای ReadOnlyRpc، quantity، rpc_reads و تشخیص خطا، `arbitrage.py` برای MarketQuote و Opportunity با base_units، `execution_model.py` برای Status، `workers.py` برای زمان‌بندی و reload و `simulation.py` برای چرخهٔ مشترک استفاده می‌شوند. قفل و تراکنش اتمی دفتر مشترک در `execution_journal.py` باقی ماند.
- **ساختار** — `dex/__init__.py` و `dex/netswap/` شامل `__init__.py`، `config.py` (Settings، atomic و RPC پیش‌فرض)، `client.py` (ceil_div و runtime_hash)، `worker.py`، `execution.py`، `adapter.py`، `journal.py`، `normal.py`، `simulation.py`، `service.py` و `abi/exchange.json` است. ورودی‌های سرویس و CLI در ریشه باقی ماندند.
- **وابستگی حذف‌شده** — `hiero-sdk-python==0.3.0` فقط برای مسیر حذف‌شده و آزمون‌های آن کاربرد داشت. در نصب مستقل جدید، ماژول SDK وجود نداشت.
- **محدودیت‌ها** — اتصال واقعی، VPS، موجودی واقعی، امضا و اجرای واقعی بررسی نشدند. هیچ دسترسی به VPS انجام نشد. اگر فایل تاریخچه شامل دفتر اضافی باشد، شروع سرویس تا بررسی تاریخچه و رفع ابهام توسط مالک مسدود می‌ماند. هیچ مهاجرت یا حذف خودکار دفتر قدیمی انجام نمی‌شود.

## بازتولید آفلاین

اجرای اولیهٔ مستقیم با ۱۵ خطا در بارگذاری ماژول‌های آزمون متوقف شد. ریشهٔ پروژه در مسیر import نبود و بسته‌های مورد نیاز نصب نبودند. پس از نصب وابستگی‌های نسخهٔ مبنا و بدون تغییر کد، فرمان `PYTHONPATH=. python tools/run_offline_tests.py` هر ۲۳۰ آزمون را گذراند. اکنون اجراکننده پس از اعمال seccomp ریشهٔ مخزن را به مسیر جست‌وجو اضافه می‌کند.

در محیط مجازی جداگانه با وابستگی‌های جدید، `python -m pip check` و `python tools/run_offline_tests.py` موفق بودند. مسدودسازی socket و socketpair پیش از discovery فعال شد و فرایندهای فرزند هم آن را به ارث بردند. دریافت بسته‌ها و عملیات GitHub خارج از آزمون بود. هیچ درخواست واقعی RPC، DEX، KuCoin، WebSocket یا Mirror Node، معامله، امضای واقعی، تأیید مجوز یا انتقال انجام نشد. فایل‌های deploy و ABI تغییری نکردند. در مبنا گردش‌کار CI در مخزن وجود نداشت.

وابستگی‌های مستقیم باقی‌مانده در `requirements.txt`

```text
eth-abi==5.2.0
pycryptodome==3.24.1
python-dotenv==1.2.4
eth-account==0.13.7
websocket-client==1.9.0
rlp==4.1.0
web3==7.14.1
```

## آزمون‌های جدید

| شناسه | کنترل و نتیجه |
| --- | --- |
| TEST-DEX-INDEPENDENCE-001 | موفق. پیمایش AST از همهٔ ماژول‌های DEX با import نسبی، مقداردهی بسته‌ها، مسیرهای مشترک و import پویا با نام ثابت. نمونهٔ منفی alpha → shared → beta شناسایی شد. نام‌هایی که در زمان اجرا ساخته می‌شوند نیاز به بازبینی دارند. |
| TEST-DEX-INDEPENDENCE-002 | موفق. مفسر تازه با منع import کد حذف‌شده و SDK، بارگذاری تنظیمات سرویس و چرخهٔ غیرفعال NetSwap. |
| TEST-DEX-INDEPENDENCE-003 | موفق. اجرای مستقل NetSwap در دو فرایند، با و بدون ماژول موقت peer. |
| TEST-DEX-INDEPENDENCE-004 | موفق. خرابی Worker و غیرفعال بودن Worker دیگر، ادامهٔ چرخهٔ سالم، رد رزرو دوم USDT و رد قفل دوم. |
| TEST-METIS-REGRESSION-001 | موفق. بازپخش DualRelay با دفتر سفارش، زمان و موجودی مشترک یکسان، مقایسهٔ متن کامل INFO، هزینه و سود، کنترل ثبت تکراری و رد Normal بدون مجوز. |
| TEST-REMOVAL-001 | موفق. بررسی مسیر حذف‌شده و کد، نمونه‌ها، وابستگی‌ها، CLI و deploy. نام‌های تاریخی و آزمون‌های منع دسترسی خارج از جست‌وجوی کد فعال‌اند. |

## تطبیق رفتار METIS

روی آرشیو Git مبنا و شاخهٔ جدید، با منع سوکت، خروجی `DualPairTests.info_cycle()` و گزارش دفتر فرضی را مقایسه کردیم. خروجی‌ها یکسان بودند. موجودی آغازین NetSwap برابر ۵۰۰ METIS و ۵۰۰۰ واحد از هر استیبل بود. KuCoin با ۱۰۰ METIS و ۵۰۰۰ USDT شروع شد.

```text
Starting arbitrage check cycle
Netswap Metis_m.USDC prices: Sell=0.59790194, Buy=0.60210648
Netswap Metis_m.USDT prices: Sell=0.79720258, Buy=0.80280864
KuCoin Metis/USDT prices: Sell=0.99000000, Buy=1.00000000
Sell Netswap, Buy KuCoin for Metis_m.USDC: Total Cost USDT=50.050000, m.USDC=29.895097, Profit=-20.154903
Buy Netswap, Sell KuCoin for Metis_m.USDC: Total Cost m.USDC=30.105324, USDT=49.450000, Profit=19.344676
Sell Netswap, Buy KuCoin for Metis_m.USDT: Total Cost USDT=50.050000, m.USDT=39.860129, Profit=-10.189871
Buy Netswap, Sell KuCoin for Metis_m.USDT: Total Cost m.USDT=40.140432, USDT=49.450000, Profit=9.309568
Eligible opportunity: Metis_m.USDC, Buy Netswap
Eligible opportunity: Metis_m.USDT, Buy Netswap
{'NetSwap': {'METIS': '600', 'm.USDT': '4959.859568', 'm.USDC': '4969.894676'}, 'KuCoin': {'METIS': '0', 'USDT': '5098.900'}}
{'trades': 2, 'pnl_usdt': Decimal('28.654244'), 'workers': {'METIS': {'trades': 1, 'pnl_usdt': Decimal('9.309568')}, 'METIS/m.USDC': {'trades': 1, 'pnl_usdt': Decimal('19.344676')}}}
```

تنظیمات سرویس دو مسیره بدون تغییر ماندند. حجم هر مسیر ۵۰، شرط سود `> 0.15`، فاصلهٔ چرخه و تلاش دوباره ۵، اعتبار قیمت ۱۰ و تازه‌سازی دوره‌ای ۱۸۰۰ ثانیه است. استیبل‌ها ۱ به ۱ محاسبه می‌شوند. هزینهٔ ۰٫۳٪ تجمیعی شامل هزینهٔ استخر است و KuCoin برابر ۰٫۱٪ است. تست‌های قبلی کنترل nonce، عملیات نامعلوم، عدم ارسال تکراری، مجوز مستقل، قفل و تازه‌سازی بعد از نتیجهٔ کامل یا ناقص را پوشش می‌دهند.

## آزمون‌های حذف‌شده

نام‌ها بدون پیشوند `test_` آمده‌اند. جابه‌جایی، تغییر نام و جایگزینی fixture در تعداد حذف‌شده محاسبه نشده‌اند. آزمون‌های عمومی تبدیل مقدار، منع سوکت، لاگ، تنظیمات، بازخوانی پس از رفع ابهام، هزینه، زمان‌بندی، منابع مشترک و KuCoin با دادهٔ مصنوعی یا NetSwap حفظ شدند.

- **test_saucerswap.py (14)** — قراردادها، SDK، کیف و دفتر اختصاصی زنجیرهٔ حذف‌شده

  `abi_load_and_selector`، `bad_quote_amount_rejected`، `native_preflight_prerequisites_and_budget`، `network_identity`، `quote_exact_volume_and_reserve_order`، `quote_expiration_at_boundary`، `read_only_estimation_and_cap`، `reorg_rejected`، `swap_deadline_slippage_and_native_value`، `transaction_reconciliation_and_duplicate_guard`، `unexpected_pair_rejected_before_pricing`، `unsigned_sdk_operations_and_max_fee`، `wallet_match_both_formats_and_mismatch`، `wrong_decimals_rejected`

- **test_arbitrage_simulation.py (7)** — هزینه و محدودیت انتقال اختصاصی، مسیر یکپارچه و CLI قدیمی

  `cli_joins_public_feed_and_builds_no_metis_worker`، `defensible_verified_hypothetical_needs_strict_threshold_and_funds`، `dex_first_two_directions_partial_without_complete_fees`، `excessive_allowance_and_fee_cap_block_hypothetical`، `public_indicative_fee_proof_cannot_be_full_even_with_native_fees`، `relay_estimate_can_be_reported_but_never_completes_native_cost`، `unproven_approval_or_association_cost_remains_partial`

- **test_correction.py (15)** — امضا، بازیابی، اعتبارسنجی و محاسبهٔ مختص اجرای بومی قبلی

  `conflicting_execution_amount_keeps_pending`، `custom_fees_and_incomplete_body_fee_fail_closed`، `deployment_mismatch_blocks_before_signing`، `ecdsa_sell_and_definitive_failure_allows_explicit_retry`، `interrupt_after_durable_begin_preserves_guard`، `legacy_journal_migration_preserves_unresolved_guard`، `manifest_validation`، `normal_and_deployment_gates_precede_key_loading`، `pending_blocks_other_executor_before_key_access`، `revoked_authorization_after_key_loading_stops_before_send`، `signed_buy_with_usdc_prerequisites`، `simulation_worker_calculates_both_sides_without_loading_key`، `stale_market_rejected_and_cost_included`، `unknown_survives_timeout_and_restart`، `wrong_key_never_admits_secret_in_error`

- **test_execution_adapters.py (3)** — آداپتور بومی، HTS و تأیید اجماع

  `association_approval_fee_and_hts_eligibility_gate`، `both_directions_match_key_and_capture_consensus_amounts`، `coordinator_executes_real_adapter_pipeline_with_synthetic_venues`

- **test_final_integration.py (3)** — HTS و استخر حذف‌شده

  `hedera_hts_bad_or_unsuccessful_reads_remain_unknown`، `hedera_hts_reads_wallet_and_both_token_rules_through_rpc`، `saucerswap_uses_configured_evm_pool_and_rejects_factory_mismatch`

- **test_simulation_reporting.py (1)** — پروفایل ۲۴ساعتهٔ حذف‌شده

  `soak_profile_uses_1000_hbar_and_simulation_mode`

## انتقال فایل‌ها

بخش‌های مورد استفادهٔ `dex_execution.py`، `metis_normal.py` و `metis_simulation.py` به ترتیب به adapter، normal و simulation در NetSwap منتقل شدند. تنظیمات سرویس و منطق دو مسیر از ورودی systemd جدا شدند. کنترل‌های اختصاصی nonce در زیرکلاس دفتر NetSwap هستند. ابزار RPC بدون بارگذاری ABI قدیمی و چرخهٔ مشترک Simulation بدون رفتار بومی قبلی استخراج شدند.

### فهرست تغییرات REMOVE-SAUCERSWAP-001

مبنای شمارش مسیرها `git diff --no-renames` است. انتقال فایل در دو فهرست ثبت شده است.

- **مسیرهای حذف‌شده (19)** — `dex/saucerswap/__init__.py`، `dex/saucerswap/abi/v1.json`، `dex/saucerswap/client.py`، `dex/saucerswap/config.py`، `dex/saucerswap/evidence.py`، `dex/saucerswap/execution.py`، `dex/saucerswap/native.py`، `dex/saucerswap/native_execution.py`، `dex/saucerswap/opportunity.py`، `dex/saucerswap/rpc.py`، `dex/saucerswap/wallet.py`، `dex_execution.py`، `examples/hbar-24h.json`، `examples/hbar.json`، `hbar_simulation.py`، `metis_normal.py`، `metis_simulation.py`، `tests/test_saucerswap.py`، `tools/check_saucerswap.py`

- **اصلاح‌شده (43)** — `.env.example`، `README.md`، `ROADMAP.md`، `arbitrage.py`، `balance_manager.py`، `config.py`، `dex/netswap/client.py`، `dex/netswap/config.py`، `dex/netswap/execution.py`، `dex/netswap/worker.py`، `examples/paper-balances.json`، `execution_journal.py`، `execution_model.py`، `kucoin/__main__.py`، `kucoin/client.py`، `kucoin/config.py`، `kucoin/transport.py`، `logging_utils.py`، `main_bot.py`، `metis_cli.py`، `metis_service.py`، `network_read.py`، `paper_fee_samples.py`، `paper_trading.py`، `requirements.txt`، `tests/test_arbitrage_simulation.py`، `tests/test_correction.py`، `tests/test_execution_adapters.py`، `tests/test_final_integration.py`، `tests/test_kucoin.py`، `tests/test_metis_dual_pair.py`، `tests/test_metis_service.py`، `tests/test_netswap.py`، `tests/test_normal_ready.py`، `tests/test_read_transport.py`، `tests/test_simulation_reporting.py`، `tests/test_trade_execution.py`، `tests/test_vps_corr.py`، `tests/test_worker_coordination.py`، `tools/check_netswap.py`، `tools/run_offline_tests.py`، `tools/simulation_24h.py`، `workers.py`

- **مسیرهای جدید (9)** — `dex/netswap/adapter.py`، `dex/netswap/journal.py`، `dex/netswap/normal.py`، `dex/netswap/service.py`، `dex/netswap/simulation.py`، `project/evidence/REMOVE-SAUCERSWAP-001.md`، `rpc.py`، `simulation.py`، `tests/test_dex_independence.py`
