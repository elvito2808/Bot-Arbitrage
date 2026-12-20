# Bot-Arbitrage — Project Roadmap / نقشه راه

## Ubeswap روی Celo — worker آفلاین V2

روی شاخهٔ `feature/celo-ubeswap-v2` از commit مبنای `d785d96ba5eb9b1124d97ef8f7bd165867afece6`، worker مستقل Ubeswap V2 برای CELO و قرارداد قدیمی Moola cUSD اضافه شد. منبع رسمی، Factory و Router را تأیید می‌کند؛ محاسبهٔ آفلاین CREATE2 با استخر اعلام‌شده برابر است. قیمت‌گذاری reserve و مقایسه با Router، ساخت و شبیه‌سازی تراکنش type-2 بدون امضا و بررسی receipt نهایی پیاده‌سازی شده‌اند. آزمون‌های آفلاین نهایی ۳۴۲ مورد موفق‌اند. تطبیق bytecode مستقر، decimals و quote زنده و بررسی مالک هنوز انجام نشده است؛ Normal، signing، ارسال تراکنش و ثبت Production وجود ندارد. [گزارش شواهد و دستور آزمون فقط‌خواندنی مالک](project/evidence/ubeswap/UBESWAP-CELO-V2-001.md)

## MM Finance روی Cronos — ادامهٔ M5 پس از دریافت کد مالک — ۲۰۲۶-۱۲-۱۹

روی شاخهٔ `feature/cronos-mmfinance` پس از `55a86aa`، تطبیق CREATE2، نرخ پویای استخر، قیمت ۵۰۰ WCRO در دو جهت، مقایسه با Router، ساخت و شبیه‌سازی بدون امضا و بررسی رسید به `dex/mmfinance/{config.py,abi.json,worker.py,receipt.py}` اضافه شد. نسخهٔ تمیز ۳۲۷ آزمون آفلاین موفق داشت، شامل ۱۴ مورد در `tests/test_mmfinance.py`. مانع بررسی فرمول برطرف شد. آزمون عملیاتی مالک و تطبیق کد مستقر باز است. [شواهد و دستور اجرای فقط‌خواندنی](project/evidence/mmfinance/M5.md)

## MM Finance روی Cronos — آزمایش M5 — ۲۰۲۶-۱۲-۱۹

شاخهٔ `feature/cronos-mmfinance` از `a900b91` برای ۵۰۰ WCRO در برابر USDC ایجاد شد. تنظیمات و بررسی فقط‌خواندنی مستقل در `dex/mmfinance/{__init__,config,worker}.py` و آزمون‌های مصنوعی در `tests/test_mmfinance.py` قرار دارند. روی نسخهٔ تمیز ۳۱۳ آزمون مبنا و ۳۱۹ آزمون نهایی با منع سوکت موفق شدند. مرحلهٔ ۲ تا دریافت کد تأییدشده و ABI و بررسی مالک باز است. قیمت‌گذاری، معامله و اتصال عملیاتی انجام نشده‌اند. [شواهد، محدودیت‌ها و دستور آزمایش مالک](project/evidence/mmfinance/M5.md)

## DEX-POLYGON-QUICKSWAP-V2-CORR-001 - 2026-12-18 UTC

On `feature/polygon-quickswap-v2` from `f5ff8266b3d174402e1da181f1f3af855b228277`,
corrected QuickSwap client payloads, fork-specific gas limits, canonical
receipt attribution and Bor fee handling. Updated config, both QuickSwap
test modules, [mission evidence](project/evidence/quickswap/DEX-POLYGON-QUICKSWAP-V2-001.md)
and [standard evaluation](project/evidence/quickswap/STANDARD.md).
Clean socket-denied `python -B tools/run_offline_tests.py` passed 301 before
and 311 after. [Correction report](project/evidence/quickswap/DEX-POLYGON-QUICKSWAP-V2-CORR-001.md)
records the remaining deployed source, ABI and token behavior blockers.
Draft PR 20 awaits Agent 0. Operational work and merge remain deferred.

## DEX-POLYGON-QUICKSWAP-V2-001 - 2026-12-18 UTC

Branch `feature/polygon-quickswap-v2` started at `ee3c751d2bc27ccd3efb953c649233394765bb0b`.
Owner scope is Polygon 137, QuickSwap V2, 10,000 ORBS against bridged USDC.e
in the specified pool only. Published V2 sources support 997/1000 reserve
pricing. CREATE2 matches the selected address. Independent choices include
same-block Router comparisons, unsigned type-2 diagnostics and strict finality.
Deployment source matching, token behavior and owner VPS verification remain
open. No profitability or production integration.

Added dex/quickswap/{__init__,config,client,receipt}.py for isolation, settings,
quotes, unsigned swaps and reconciliation. Added tests/test_quickswap.py and
tests/test_quickswap_receipt.py. Clean `python -B tools/run_offline_tests.py`
passed 290 baseline and 301 final tests. See the [mission evidence](project/evidence/quickswap/DEX-POLYGON-QUICKSWAP-V2-001.md)
for dated sources, decisions, cache caveat and owner procedure. The [separate
v0.1 evaluation](project/evidence/quickswap/STANDARD.md) recommends optional
CREATE2 validation alongside runtime checks and explicit proxy evidence.

## BALANCE-REPORTING-001

Owner requires identical opportunity/funding reporting in Normal and Dry-Run, with persistent hypothetical inventory in Dry-Run and actual account funds in Normal. Record above-threshold opportunities independently of funding, report insufficient balances with amounts when available, and suppress misleading No Arbitrage summaries. Existing settlement, refresh scheduling, safety gates and pricing are retained. Changes on fix/arbitrage-balance-reporting; offline tests not executed by Agent 0. No merge authorized.

## BOT-SIMPLIFY-001 — Agent 0 delayed receipt correction

Owner requested correction of PR #17. Retain the live process's original KuCoin FOK plan across unresolved DEX polls until an order is journaled or the trade terminates. Consume the single retry opportunity even when preflight fails or the signed hash is unchanged; preserve the two-attempt cap and read-only restart recovery. Delayed completion retains the original admitted FOK limit, not a fresh or widened price; an expired snapshot does not guarantee execution. Added two offline regression tests for delayed success after unresolved attempts and failed retry preflight. Agent 0 has not executed the suite or contacted live services. No merge authorized.

## BOT-SIMPLIFY-001

شاخهٔ `refactor/bot-simplify` از `3c455ec` برای بررسی مالک آماده شده است. این مأموریت در موضوع ترتیب اجرا و تلاش مجدد بر یادداشت‌های قدیمی‌تر تقدم دارد. ابتدا تأیید DEX و سپس یک سفارش KuCoin انجام می‌شود. سقف دو تلاش با ضریب پیش‌فرض ثابت ۲ و خطر اجرای تکراری پس از Timeout مستند شده است.

ABI استاندارد NetSwap، اعتبارسنجی راه‌اندازی، پایش نقدینگی، قیمت مستقل هر مسیر، هماهنگی موجودی و تنظیمات CLI در [گزارش مأموریت](project/evidence/BOT-SIMPLIFY-001.md) آمده‌اند. منتظر بازبینی مالک هستیم. ادغام و استقرار انجام نشده‌اند.

## CLI-TX-CONTROLS-001 — 2026-12-15

Owner requested CLI editing of shared NetSwap `slippage_bps`, `deadline` (seconds), and `fee_cap` (METIS, L2 transaction gas). Defaults remain 1, 30, 0.01. Both routes inherit the controls; existing atomic config validation and reload boundaries are retained. Added offline CLI persistence and rejection test; suite not executed by Agent 0. Owner authorized merging PRs #15 and #16; no VPS or live execution authorized by this change.

## CLI-NORMAL-FINAL-CORR-001 — PR #16

هر دو گزینهٔ Status فقط ActiveState را می‌خوانند. Profit سهم ارزش‌گذاری مستقل، سود محاسبه‌شده با Fill VWAP همان سفارش و مبالغ تاریخی فاقد نوع ارزش‌گذاری را جدا نمایش می‌دهد. نتیجهٔ نامعلوم در جمع وارد نمی‌شود.

مرجع تصمیم مالک، پاسخ مستقیم در گفت‌وگوی Codex در مأموریت `NORMAL-PNL-FIX-001`، گزینهٔ دوم پرسش «برای معاملات فاقد این نرخ چه سیاستی را تصویب می‌کنید؟» پیش از ثبت `e4df310` است. متن کامل پاسخ مالک در همان گفت‌وگو آمده است.

> تصویب ارزش‌گذاری گس با میانگین وزنی Fill واقعی KuCoin همان معامله و برابری ۱:۱ استیبل‌ها برای گزارش Normal

این مرجع پاسخ در گفت‌وگو است و پیوند عمومی مستقل در GitHub ندارد.

[شواهد اصلاح نهایی](project/evidence/CLI-NORMAL-FINAL-CORR-001.md) · ۲۱۶ تست مبنا و ۲۱۹ تست نهایی موفق · وابسته به PR #15 و در انتظار بررسی Agent 0.

## NORMAL-PNL-FIX-001 — PR #16

تصمیم مالک برای گزارش Normal در هر دو مسیر NetSwap بر محدودیت پیشین تبدیل گس و استیبل‌ها مقدم است. هر دو استیبل برابر USDT و گس واقعی با میانگین وزنی Fillهای KuCoin همان معامله ارزش‌گذاری می‌شود. فقط دو سمت کامل و هم‌حجم با شواهد کافی سود یا زیان معلوم دارند. تاریخچه بازسازی نمی‌شود. مدل تصمیم‌گیری و Dry-Run تغییری نکرده‌اند.

[شواهد و نمونه محاسبات](project/evidence/NORMAL-PNL-FIX-001.md) · ۲۰۹ تست مبنا و ۲۱۶ تست نهایی موفق · آمادهٔ بررسی Agent 0 در PR #16 وابسته به #15. پذیرش و استقرار با مالک است.

## CLI-NORMAL-SIMPLIFY-001

تصمیم قطعی مالک در این تحویل جایگزین همهٔ الزام‌های قبلی دربارهٔ مجوز جداگانهٔ Normal می‌شود. انتخاب Normal توسط اپراتور مجاز برای هر دو مسیر NetSwap معتبر است. پیش‌فرض نصب Dry-Run است. در این مأموریت سرویس واقعی فعال نشد.

- شاخهٔ `refactor/cli-normal-simplify` از `4c92540a4c1156370d86a73a4d32311bada1f7ff` ساخته شد. وابستگی به [PR #15](https://github.com/elvito2808/Bot-Arbitrage/pull/15) تا ادغام آن برقرار است.
- منوی عمومی از منوی NetSwap جدا شد. کنترل ارسال به حالت جاری، مالکیت قفل، اعتبار موجودی، زمان و دفتر وابسته است. هنگام تغییر حالت سرویس، توقف تمیز و تعیین تکلیف عملیات جاری قبل از ذخیره و راه‌اندازی بررسی می‌شود.
- اجرای آفلاین پیش از تغییر ۱۹۳ از ۱۹۳ و پس از تغییر ۲۰۹ از ۲۰۹ موفق بود. ۱۷ آزمون جدید اضافه و یک آزمون مختص مجوز حذف شد. مدل هزینه، سود و لاگ Dry-Run حفظ شد.
- [راهنمای نصب و کنترل](README.md) و [شواهد مأموریت](project/evidence/CLI-NORMAL-SIMPLIFY-001.md) شامل مسیرها، آزمون‌ها و محدودیت‌ها هستند. بررسی مستقل Agent 0، پذیرش مالک و بررسی واقعی VPS و حساب‌ها باز است. سوابق قبلی در ادامه تاریخی‌اند.

## REMOVE-SAUCERSWAP-001

مالک پروژه دستور حذف کامل SaucerSwap، Hedera و HBAR را صادر کرد. این تصمیم و قانون DEX-INDEPENDENCE-001 بر تمام برنامه‌ها و تصمیم‌های متعارض قبلی مقدم‌اند. تنها DEX فعال NetSwap است. اسناد مأموریت‌های گذشته و شواهد تحویل‌های قبلی برای سابقه حفظ می‌شوند.

- **وضعیت** — پیاده‌سازی و آزمون آفلاین انجام شد. بررسی مستقل Agent 0 و تأیید مالک باز است. Normal غیرفعال است.
- **مبنا** — `b00069ffa4429d60ffd9fabbe381d562a234fff5` روی `main`. تفاوت آن با نسخهٔ پذیرفته‌شدهٔ `86db6258262cb2e945e87b22443304817f1d754c` محدود به README و ROADMAP بود.
- **نتیجه** — پیش از تغییر ۲۳۰ از ۲۳۰ و پس از تغییر ۱۹۳ از ۱۹۳ آزمون با منع سوکت گذشت. ۴۳ سناریوی اختصاصی حذف و ۶ آزمون پذیرش اضافه شد. بازپخش یکسان دو معاملهٔ فرضی روی هر دو نسخه سود 28.654244 USDT داد. قیمت‌ها، هزینه‌ها، موجودی نهایی و متن گزارش یکسان بودند.
- **زیرساخت** — `config.py` برای address، https_rpc و خواندن فایل محلی، `network_read.py` برای RpcError و TransportError، `rpc.py` برای ReadOnlyRpc، quantity، rpc_reads و تشخیص خطا، `arbitrage.py` برای MarketQuote و Opportunity با base_units، `execution_model.py` برای Status، `workers.py` برای زمان‌بندی و reload و `simulation.py` برای چرخهٔ مشترک استفاده می‌شوند. قفل و تراکنش اتمی دفتر مشترک در `execution_journal.py` باقی ماند.
- **ساختار** — `dex/__init__.py` و `dex/netswap/` شامل `__init__.py`، `config.py` (Settings، atomic و RPC پیش‌فرض)، `client.py` (ceil_div و runtime_hash)، `worker.py`، `execution.py`، `adapter.py`، `journal.py`، `normal.py`، `simulation.py`، `service.py` و `abi/exchange.json` است. ورودی‌های سرویس و CLI در ریشه باقی ماندند.
- **وابستگی حذف‌شده** — `hiero-sdk-python==0.3.0` فقط برای مسیر حذف‌شده و آزمون‌های آن کاربرد داشت. در نصب مستقل جدید، ماژول SDK وجود نداشت.
- **محدودیت‌ها** — اتصال واقعی، VPS، موجودی واقعی، امضا و اجرای واقعی بررسی نشدند. هیچ دسترسی به VPS انجام نشد. اگر فایل تاریخچه شامل دفتر اضافی باشد، شروع سرویس تا بررسی تاریخچه و رفع ابهام توسط مالک مسدود می‌ماند. هیچ مهاجرت یا حذف خودکار دفتر قدیمی انجام نمی‌شود.

[شواهد و فهرست آزمون‌ها](project/evidence/REMOVE-SAUCERSWAP-001.md) · [قانون دائمی استقلال](#dex-independence-001)

## FINAL-OWNER-ACCEPT-001 — 2026-12-15

مالک نسخه `86db6258262cb2e945e87b22443304817f1d754c` را پس از مشاهده چرخه‌های VPS و قالب جدید پذیرفت و دستور نهایی‌سازی main و حذف شاخه‌های اضافی را صادر کرد. PR #13 ادغام شد. توسعه محدوده فعلی METIS پایان یافت. 230 آزمون آفلاین طبق گزارش Codex؛ VPS طبق خروجی مالک، نه اجرای مستقل Agent 0. Normal و HBAR در سرویس فعلی غیرفعال هستند. این ثبت بر وضعیت‌های تاریخی متعارض مقدم است. [راهنمای نهایی](README.md) · [شواهد تحویل](project/evidence/METIS-LOG-FORMAT-001.md).

## METIS-VPS-CORR-001 — PR 13

[Delivery evidence and owner VPS upgrade](project/evidence/METIS-VPS-CORR-001.md) · 226 offline tests passed. Install the shared tmpfiles lock before service startup. Both routes use 1800-second periodic refresh with immediate updates after successful or incomplete trades. Normal remains inactive. Owner validation precedes the final multi-day Dry-Run.

## METIS-OWNER-SIMPLIFY-001 — PR 13

[Owner override and offline evidence](project/evidence/METIS-OWNER-SIMPLIFY-001.md) · 216 tests passed. Both METIS pairs use 0.1% KuCoin USDT and 0.3% aggregate NetSwap/Metis assumptions. The service uses direct venue observations and single-attempt legs. Normal stays inactive pending separate owner authorization. This entry supersedes conflicting METIS gates and retry instructions below.

> **مرجع اصلی و الزامی پروژه.** هر گفتگوی جدید، هر عامل کدنویسی و هر مرحله اجرا باید **قبل از هر اقدام** آخرین نسخه این فایل را از شاخه `main` بخواند و با تصمیمات، وضعیت و موارد باز آن هماهنگ شود.
>
> **آخرین به‌روزرسانی:** 2026-12-15
> **وضعیت کل پروژه:** نسخه نهایی محدوده فعلی METIS پذیرفته و ادغام شد؛ Normal غیرفعال است.
> **مخزن اصلی:** `elvito2808/Bot-Arbitrage` — private — `main`
> **مالک تصمیمات:** مالک پروژه؛ هیچ فرض نامطمئنی به‌جای تأیید مالک ثبت نشود.

## 1. هدف و محدوده

ساخت ربات آربیتراژ با سادگی عملیاتی و ساختار قابل‌درک ربات قبلی Zilliqa، همراه با قابلیت افزودن DEXها، شبکه‌ها، جفت‌ارزها و Workerهای جدید. یک فرایند اصلی Python چند Worker مستقل را با منطق مشترک آربیتراژ اجرا می‌کند. هر DEX تمام تنظیمات شبکه و قراردادها، ABIها، توکن‌ها، استخرها، اتصال، دریافت قیمت، موجودی و عملیات معاملاتی مختص خود را در پوشه خودش نگه می‌دارد. KuCoin نیز Client مستقل و مشترک میان Workerها دارد. مالک باید بتواند حجم، آستانه سود، جفت‌ارز، RPC و فعال بودن Worker را بدون ویرایش منطق اصلی تغییر دهد.

پروژه قبلی `elvito2808/Arbitrage-multi-Dex` و ربات `elvito2808/arbitragebot` صرفاً منابع مقایسه و استفاده انتخابی از کد هستند؛ **نباید تغییر داده شوند**. معماری پیچیده، مدیریت چندلایه ایجنت‌ها و فرایندهای غیرضروری پروژه پیشین به مخزن جدید منتقل نشوند.

## 2. قوانین قطعی و غیرقابل چشم‌پوشی

1. **تست‌ها فقط داخلی و آفلاین هستند.** هیچ تست انجام‌شده توسط دستیار، Codex، ایجنت یا CI نباید درخواست اینترنتی/شبکه‌ای واقعی به RPC، DEX، KuCoin، WebSocket، Mirror Node، API بیرونی یا سرویس مشابه بفرستد. از mock، fixture و داده مصنوعی برای سنجش ارتباط داخلی کد، محاسبات و منطق استفاده شود. تست‌های امنیتی/محاسباتی داخلی در صورت لزوم مجازند، اما نباید به تست اتصال برخط تبدیل شوند.
2. **درستی داده‌های بیرونی باید تحقیق شود.** ممنوعیت تست آنلاین مانع تحقیق درباره ABI واقعی، آدرس قراردادها، آدرس و decimals توکن‌ها، نوع استخر، chain ID، Router، روش قیمت‌گذاری، کارمزدها و مشخصات API نیست. پیش از کدنویسی، هر داده از مستندات رسمی، مخازن رسمی قراردادها، اکسپلورر معتبر یا منبع قابل استناد استخراج و منبع، تاریخ و میزان اطمینان ثبت شود. هیچ مقدار نمونه، حدسی یا ABI ساختگی نباید به‌عنوان مقدار واقعی وارد پیاده‌سازی شود. اگر تأیید ممکن نیست، مورد در وضعیت «نامشخص/نیازمند تأیید» باقی بماند.
3. **محدودیت دسترسی ایران/VPN/VPS واقعی است.** قطع اتصال، 403، timeout، تحریم، IPv4/IPv6، DNS و محدودیت ارائه‌دهنده بدون شواهد کافی خطای نرم‌افزار تلقی نشوند. تجربه نسخه قبلی Zilliqa درباره مشکل IPv6 و KuCoin WebSocket هنگام طراحی بررسی شود. هیچ تغییر سراسری سیستم‌عامل یا راهکار دور زدن محدودیت‌ها بدون آگاهی و تأیید مالک اعمال نشود.
4. **بررسی اتصال واقعی بر عهده مالک در VPS است.** وقتی مرحله‌ای آماده شد، دستور اجرای مستقیم و غیرمعاملاتی ارائه می‌شود. مالک خروجی را گزارش می‌کند. دستیار/ایجنت نباید از محیط خود تست آنلاین اجرا کنند و نباید موفقیت تست داخلی را با تأیید عملکرد VPS برابر بداند. هیچ معامله واقعی بدون مجوز صریح مالک انجام نمی‌شود.
5. **نقشه راه باید زنده بماند.** بعد از هر تصمیم، تغییر طراحی، پیاده‌سازی، نتیجه تست داخلی، گزارش VPS مالک یا رفع مانع، همین فایل در همان تغییر/تحویل به‌روز شود. هر رکورد باید بگوید چه تصمیم یا کاری انجام شد، وضعیت واقعی چیست، کدام فایل تغییر کرد، چه شواهدی وجود دارد، چه چیزی هنوز باز است و قدم بعد چیست. «کامل» فقط برای دامنه‌ای که واقعاً تأیید شده به کار رود.
6. **شروع هر گفتگو:** نخست `ROADMAP.md` در `main` خوانده شود؛ سپس فقط فایل‌های مرتبط و در صورت لزوم مخازن مرجع. اگر اطلاعات پیشین در دسترس نیست، صریح اعلام و سؤال مشخص پرسیده شود. هیچ‌گاه از کاربر خواسته نشود هر بار خلاصه کل پروژه را بازنویسی کند. در پاسخ‌ها مشخص باشد کدام موضوع تصمیم قطعی و کدام فقط پیشنهاد است.
7. **حفظ کنترل مالک:** فایل‌ها و تنظیمات ساده و قابل توضیح باشند. از سخت‌کد کردن مقادیر Worker در اعتبارسنجی‌های پنهان و از کپی ناخواسته معماری پروژه قبلی پرهیز شود.
8. **امنیت کلیدها:** `.env`، کلید خصوصی، API secret و سایر اسرار هرگز در GitHub، لاگ و خروجی تست ثبت نشوند. تست‌ها از داده آزمایشی استفاده کنند.

### CLI-DEX-001

واحد مدیریت CLI یک DEX است، نه جفت ارز.

هر DEX یک منوی مستقل برای مدیریت، تنظیمات، حالت اجرا، لاگ و گزارش سود دارد.

تمام جفت‌های فعال یک DEX از حالت اجرایی مشترک آن استفاده می‌کنند.

افزودن یا حذف یک DEX نباید باعث تغییر کد داخلی یا منوی اختصاصی سایر DEXها شود.

انتخاب Normal توسط اپراتور مجاز CLI برای انتخاب حالت معاملات واقعی کافی است و هیچ مجوز نرم‌افزاری جداگانه لازم نیست.

کنترل‌های صحت معامله، امنیت اطلاعات حساب و جلوگیری از اجرای ناخواسته در Dry-Run الزامی باقی می‌مانند.

قانون `DEX-INDEPENDENCE-001` نیز بدون تغییر معتبر است.

### DEX-INDEPENDENCE-001

هر DEX یک ماژول مستقل است و باید تمام منطق اختصاصی خود را در پوشه اختصاصی خود نگهداری کند.

1. هیچ DEX مجاز به Import مستقیم یا غیرمستقیم از ماژول DEX دیگر نیست.
2. هیچ Client، Worker، تنظیمات یا کلاس اجرایی اختصاصی یک DEX نباید از کلاس اختصاصی DEX دیگر ارث‌بری کند.
3. اضافه شدن DEX جدید نباید مستلزم تغییر کد داخلی DEXهای موجود باشد.
4. حذف یک DEX نباید باعث خطای Import، اختلال در راه‌اندازی یا تغییر رفتار سایر DEXها شود.
5. غیرفعال بودن یا خرابی اتصال یک DEX نباید مانع عملکرد مستقل سایر DEXها شود.
6. ابزارهای واقعاً مشترک باید در زیرساخت عمومی پروژه قرار بگیرند، نه در پوشه یک DEX خاص.
7. زیرساخت عمومی نباید برای استفاده توسط یک DEX به بارگذاری اجباری DEX دیگری نیاز داشته باشد.
8. تنظیمات شبکه، قراردادها، ABI، توکن‌ها، استخرها، قیمت‌گذاری، موجودی و عملیات معاملاتی اختصاصی هر DEX باید در محدوده همان DEX باقی بمانند.
9. کتابخانه‌های اختصاصی یک DEX نباید برای Import یا اجرای سایر DEXها ضروری باشند.
10. تغییرات لازم در ثبت Worker، تنظیمات عمومی، CLI و فهرست DEXهای پشتیبانی‌شده مجاز هستند؛ اما نباید منطق داخلی سایر DEXها را تغییر دهند.
11. مدیریت منابع مشترک مانند موجودی KuCoin و قفل اجرای معاملات باید حفظ شود. استقلال DEXها به معنی حذف کنترل منابع مشترک یا کنترل‌های ایمنی نیست.
12. رعایت این قانون شرط الزامی پذیرش تمام Pull Requestهای آینده است.

این قانون تصمیم قطعی مالک پروژه است و هیچ عامل توسعه‌ای مجاز به نقض آن نیست.

### فهرست تغییرات REMOVE-SAUCERSWAP-001

مبنای شمارش مسیرها `git diff --no-renames` است. انتقال فایل در دو فهرست ثبت شده است.

- **مسیرهای حذف‌شده (19)** — `dex/saucerswap/__init__.py`، `dex/saucerswap/abi/v1.json`، `dex/saucerswap/client.py`، `dex/saucerswap/config.py`، `dex/saucerswap/evidence.py`، `dex/saucerswap/execution.py`، `dex/saucerswap/native.py`، `dex/saucerswap/native_execution.py`، `dex/saucerswap/opportunity.py`، `dex/saucerswap/rpc.py`، `dex/saucerswap/wallet.py`، `dex_execution.py`، `examples/hbar-24h.json`، `examples/hbar.json`، `hbar_simulation.py`، `metis_normal.py`، `metis_simulation.py`، `tests/test_saucerswap.py`، `tools/check_saucerswap.py`

- **اصلاح‌شده (43)** — `.env.example`، `README.md`، `ROADMAP.md`، `arbitrage.py`، `balance_manager.py`، `config.py`، `dex/netswap/client.py`، `dex/netswap/config.py`، `dex/netswap/execution.py`، `dex/netswap/worker.py`، `examples/paper-balances.json`، `execution_journal.py`، `execution_model.py`، `kucoin/__main__.py`، `kucoin/client.py`، `kucoin/config.py`، `kucoin/transport.py`، `logging_utils.py`، `main_bot.py`، `metis_cli.py`، `metis_service.py`، `network_read.py`، `paper_fee_samples.py`، `paper_trading.py`، `requirements.txt`، `tests/test_arbitrage_simulation.py`، `tests/test_correction.py`، `tests/test_execution_adapters.py`، `tests/test_final_integration.py`، `tests/test_kucoin.py`، `tests/test_metis_dual_pair.py`، `tests/test_metis_service.py`، `tests/test_netswap.py`، `tests/test_normal_ready.py`، `tests/test_read_transport.py`، `tests/test_simulation_reporting.py`، `tests/test_trade_execution.py`، `tests/test_vps_corr.py`، `tests/test_worker_coordination.py`، `tools/check_netswap.py`، `tools/run_offline_tests.py`، `tools/simulation_24h.py`، `workers.py`

- **مسیرهای جدید (9)** — `dex/netswap/adapter.py`، `dex/netswap/journal.py`، `dex/netswap/normal.py`، `dex/netswap/service.py`، `dex/netswap/simulation.py`، `project/evidence/REMOVE-SAUCERSWAP-001.md`، `rpc.py`، `simulation.py`، `tests/test_dex_independence.py`

## بایگانی طراحی و سوابق تحویل

بخش‌های بعدی سوابق تاریخی هستند. برنامه‌ها و ساختارهای متعارض قدیمی اعتبار اجرایی ندارند. برای وضعیت جاری به ابتدای این فایل و README مراجعه کنید.

## 3. طراحی ساختار — مورد تأیید مالک (فهرست پیشنهادی فایل‌ها)

```text
Bot-Arbitrage/
├── main_bot.py                 # نقطه ورود، چرخه عمر و اجرای همزمان Workerها
├── arbitrage.py                # منطق مشترک محاسبه دوطرفه و هماهنگی معامله
├── workers.py                  # تنظیمات مستقل هر Worker
├── balance_manager.py          # رزرو و آزادسازی منابع مشترک
├── logging_utils.py            # گزارش‌های عمومی، خطا و معامله
├── config.py                   # تنظیمات عمومی ربات
├── dex/
│   ├── saucerswap/
│   │   ├── __init__.py
│   │   ├── config.py           # Hedera RPC، chain ID، توکن، استخر، Router
│   │   ├── client.py           # اتصال، قیمت، نقدینگی، موجودی، swap و receipt
│   │   └── abi/                # ABIهای معتبر اختصاصی
│   └── netswap/
│       ├── __init__.py
│       ├── config.py           # Metis RPC، chain ID، توکن، استخر، Router
│       ├── client.py           # اتصال، قیمت، نقدینگی، موجودی، swap و receipt
│       └── abi/                # ABIهای معتبر اختصاصی
├── kucoin/
│   ├── __init__.py
│   ├── config.py               # API، WebSocket، fee و timeout
│   └── client.py               # REST/WS، قیمت، موجودی و سفارش
├── tools/
│   ├── check_saucerswap.py     # دستور تشخیص واقعی برای اجرای دستی مالک روی VPS
│   ├── check_netswap.py        # دستور تشخیص واقعی برای اجرای دستی مالک روی VPS
│   └── check_kucoin.py         # دستور تشخیص واقعی برای اجرای دستی مالک روی VPS
├── logs/                       # فقط محلی، در Git ثبت نشود
├── .env                        # فقط محلی، در Git ثبت نشود
├── .env.example                # نام متغیرهای مجاز، بدون secret
├── .gitignore
├── requirements.txt
├── README.md                   # راهنمای فارسی نصب، تنظیمات و اجرا
├── PROJECT.md                  # در صورت نیاز، خلاصه اهداف و تصمیمات
└── ROADMAP.md                  # تنها مرجع زنده وضعیت، تصمیمات و پیشرفت
```

**توجه:** نام ابزارها و توابع در طراحی پیشین پیشنهاد بودند؛ وجود این ساختار به معنی پیاده‌سازی یا تأیید فنی آن‌ها نیست. فایل‌های `tools/check_*.py` در صورت توسعه، برای **اجرای دستی توسط مالک روی VPS** هستند؛ هرگز در تست‌های خودکار و آفلاین اجرا نشوند. تعداد و نام واقعی ABIها بر اساس قراردادهای تأییدشده تعیین شود.

## 4. تصمیمات پیشین مرتبط — تأیید شده، با ضرورت تطبیق در طراحی جدید

- دو Worker اولیه: `HBAR` با SaucerSwap/Hedera و KuCoin `HBAR-USDT` و `METIS` با NetSwap/Metis و KuCoin `METIS-USDT`.
- مقادیر اولیه حجم: HBAR = `10000` و METIS = `50`، با امکان تغییر آزاد در `workers.py`.
- آستانه سود اولیه برای هر Worker: `0.15 USDT`، جداگانه قابل تنظیم؛ سنجش فرصت در **هر دو جهت**.
- هیچ انتقال دارایی بین والت‌ها، شبکه‌ها یا صرافی‌ها انجام نشود.
- RPCها باید از تنظیمات مالک خوانده شوند و قابل تغییر باشند؛ بازه دریافت قیمت نمونه قبلی `10s`، عمر اعتبار قیمت `5s` و انتظار نتیجه تراکنش `30s` بوده‌اند؛ پیش از انتقال جزئیات به طراحی جدید تطبیق شوند.
- بعد از timeout تراکنش، قبل از هر ارسال مجدد نتیجه تراکنش قبلی مشخص شود.
- حالت Simulation برای مشاهده و محاسبه بدون معامله واقعی لازم است؛ فعال‌کردن Normal واقعی نیازمند تأیید جداگانه.
- مشترک بودن KuCoin بین Workerها نباید باعث مصرف همزمان موجودی واحد شود.
- داده‌ها و اطلاعات مالی قطعی مانند decimals، هزینه شبکه و کارمزد واقعی بدون منبع معتبر نباید فرض شوند.

این بخش فقط تصمیم‌های دارای سابقه روشن را حفظ می‌کند؛ **ابهامات اجرای واقعی، روش امضا، ترتیب اجرای دو سمت، رفتار خطا و وضعیت تطبیق با معماری جدید هنوز نیازمند بررسی‌اند**.

### 4.1. تصمیمات قطعی Workerها — 2026-12-07

1. هر Worker فقط یک حجم معاملاتی و یک آستانه سود مستقل دارد؛ قابلیت چند حجم در یک Worker پیاده‌سازی نشود.
2. هر مسیر آربیتراژ (DEX، جفت DEX و جفت KuCoin) یک Worker مستقل با نام یکتا است؛ اشتراک شبکه، ارز یا DEX مانع تعریف Worker جداگانه نیست.
3. اعمال تغییر تنظیمات حین اجرا فقط با دستور دستی `RELOAD`؛ بارگذاری خودکار ممنوع است. جزئیات دامنه و زمان اعمال تغییرات هنوز باز است.
4. هر Worker پس از آماده شدن اتصالات موردنیاز خودش شروع می‌شود؛ خرابی یک شبکه نباید مانع شروع Worker سالم شود. Worker دارای مشکل برای اتصال مجدد تلاش می‌کند.
5. فاصله بررسی قیمت مستقل و قابل تنظیم، مقدار اولیه ۱۰ ثانیه برای هر Worker؛ KuCoin قیمت‌ها را پیوسته از WebSocket دریافت می‌کند و Worker آخرین قیمت معتبر را مصرف می‌کند. جزئیات اعتبار و fallback هنوز باز است.

### 4.2. تنظیمات عمومی و Logging — تصمیمات مالک 2026-12-07

- ۶: RELOAD دستی برای حجم، سود، فاصله چرخه، فعال بودن Worker، سطح لاگ و حالت اجرا؛ Normal نیازمند تأیید صریح. افزودن Worker، تغییر RPC، قرارداد یا کلید نیازمند restart. تغییر پس از تعیین تکلیف معامله جاری؛ تنظیم نامعتبر رد و تنظیم قبلی حفظ شود.
- ۷: Simulation اطلاعات واقعی را هنگام اجرای مالک دریافت و قیمت، هزینه، سود و کفایت موجودی را بررسی می‌کند؛ بدون امضا، approve، سفارش یا تراکنش واقعی.
- ۸: موجودی هنگام شروع، هر ۳۰۰ ثانیه (قابل تنظیم)، قبل و پس از تعیین نتیجه معامله به‌روز شود.
- ۹: اعتبار قیمت ۵ ثانیه؛ قیمت نامعتبر یا ناموجود مانع معامله در چرخه جاری است.
- ۱۰: انتظار نتیجه DEX ۳۰ ثانیه؛ timeout شکست قطعی نیست؛ پیش از ارسال مجدد وضعیت قبلی بررسی شود.
- ۱۱: مالک الگوی پیشنهادی Logging را تغییر داد: مدل گزارش و لاگ ربات Zilliqa مستقیماً مبنا باشد و برای هر Worker پیاده‌سازی شود. منابع بررسی‌شده: [logging_utils.py](https://github.com/elvito2808/arbitragebot/blob/HEAD/logging_utils.py) و [main_bot.py](https://github.com/elvito2808/arbitragebot/blob/HEAD/main_bot.py). الگوی واقعی شامل گزارش اتصال، ABI، والت، موجودی، شروع چرخه، قیمت‌ها، فرصت/عدم فرصت، اجرای معامله، نتیجه، خطا و پایان چرخه است؛ فایل‌های عمومی، خطا و معامله و گردش فایل در نسخه مرجع وجود دارند. تطبیق نام Worker، ارز و DEX لازم است؛ رفتار معاملاتی قدیمی، چند حجم، Telegram و سیاست retry صرفاً به دلیل وجود در نسخه مرجع منتقل نشوند. ۱۲: گزینه B تأیید شد؛ هر Worker پوشه مستقل logs/<worker>/ با arbitrage_bot.log، errors.log و trades.log دارد. پوشه هنگام راه‌اندازی ایجاد شود.

### 4.3. رابط مشترک — تصمیمات ۱۳ تا ۱۶ (2026-12-07)

- ۱۳: هر DEX مستقل با رابط مشترک اتصال، موجودی، نقدینگی، قیمت، تخمین هزینه، خرید، فروش و نتیجه تراکنش؛ جزئیات داخلی اختصاصی و نام دقیق توابع در پیاده‌سازی تعیین شود. ماژول اضافی رابط لازم نیست.
- ۱۴: خروجی DEX شامل حجم، قیمت مؤثر خرید/فروش، مبلغ کل خرید/فروش، هزینه شبکه، کارمزد استخر، زمان و وضعیت دریافت است. اثر حجم بر قیمت لحاظ شود؛ هزینه‌ای که در مبلغ لحاظ شده دوباره کسر نشود.
- ۱۵: خروجی KuCoin شامل حجم، قیمت مؤثر خرید/فروش، مبلغ کل، کارمزد هر سمت، حجم قابل معامله، زمان و وضعیت دریافت است. عمق واقعی بازار برای کل حجم لحاظ شود؛ بهترین bid/ask به تنهایی کافی نیست.
- ۱۶: ارزش محاسباتی USDT، USDC و m.USDT ثابت ۱:۱ است؛ اختلاف واقعی ارزش در سود محاسبه‌شده منعکس نمی‌شود.

## 5. وضعیت بخش‌های پروژه

واژه‌های مجاز وضعیت: `پیشنهادی`، `تأیید طراحی`، `در حال پیاده‌سازی`، `تست داخلی انجام شد`، `در انتظار بررسی VPS مالک`، `تأیید عملکرد توسط مالک`، `نیازمند اصلاح`.

| بخش | وضعیت در 2026-12-07 | نتیجه/ملاحظات | اقدام بعد |
|---|---|---|---|
| مخزن جدید | ایجاد شده توسط مالک | private، main | حفظ و استفاده به عنوان مقصد |
| ساختار پروژه | تأیید طراحی | ساختار ساده شبیه ربات Zilliqa | تعیین جزئیات پیش از پیاده‌سازی |
| سیاست تست و تحقیق | تأیید مالک | فقط تست داخلی آفلاین؛ تحقیق صحت داده‌های خارجی الزامی | رعایت در تمام مراحل |
| راهبرد VPS و محدودیت ایران | تأیید مالک | نتیجه اتصال در محیط توسعه معیار رد کد نیست | طراحی سازگار و دریافت گزارش مالک |
| مستندسازی پیشرفت | در حال راه‌اندازی | ROADMAP.md مرجع مرکزی | بروزرسانی در هر مرحله |
| تنظیمات عمومی و Workerها | تأیید طراحی | تصمیمات ۱ تا ۱۰ ثبت شدند | طراحی رابط مشترک |
| Logging | تأیید طراحی | الگوی واقعی Zilliqa و فایل‌های مستقل هر Worker | پیاده‌سازی در مرحله مربوط |
| رابط مشترک DEX و KuCoin | تأیید طراحی | تصمیمات ۱۳ تا ۱۶ | تعیین جزئیات در پیاده‌سازی |
| SaucerSwap / Hedera | تست داخلی انجام شد | ۳۴ تست طبق گزارش Codex؛ هسته آفلاین بررسی شده، Normal غیرفعال | تکمیل آداپتور عملیاتی و شواهد استقرار/هزینه در یکپارچه‌سازی نهایی؛ VPS پس از همه مراحل |
| NetSwap / Metis | تست داخلی انجام شد | پیاده‌سازی آفلاین مطابق تصمیمات ۳۳ تا ۳۹؛ Normal غیرفعال | تأیید ABI و استخر مستقر، سقف کامل L1/L2 و یکپارچه‌سازی نهایی |
| KuCoin | تست داخلی انجام شد | Classic Spot طبق تصمیمات ۴۰ تا ۴۸؛ Normal غیرفعال | بررسی مستقل، تأیید تنظیمات حساب و یکپارچه‌سازی در مراحل بعد |
| منطق آربیتراژ | تست داخلی انجام شد | محاسبهٔ مشترک دوطرفه با تفکیک هزینه، شواهد و موجودی | بررسی مستقل و یکپارچه‌سازی مراحل بعد |
| مدیریت موجودی مشترک | تست داخلی انجام شد | snapshot مشترک و رزرو اتمی تزریقی در یک فرایند | بررسی مستقل؛ اتصال اجرای آینده و بازیابی بین بازارها باز است |
| اجرای همزمان Workerها | تست داخلی انجام شد | Thread مستقل HBAR و METIS با یک جریان عمومی KuCoin | بررسی مستقل Project Agent 0 |
| Simulation | تست داخلی انجام شد | Workerهای HBAR و METIS فقط‌خواندنی | بررسی VPS فقط توسط مالک پس از تمام مراحل |
| معاملات واقعی | **اجازه اجرا صادر نشده** | نیازمند تأیید جداگانه مالک | فعلاً فقط طراحی |
| بررسی عملی روی VPS | **هنوز انجام نشده** | صرفاً مالک اجرا و نتیجه را گزارش می‌کند | پس از تکمیل همه مراحل ربات طبق تصمیم مالک |

**شواهد تحویل کنونی از تست داخلی آفلاین به دست آمده‌اند. بررسی واقعی VPS پس از تمام مراحل بر عهدهٔ مالک است.**

## 6. ترتیب مراحل پیشنهادی (نه مجوز اجرای خودکار)

1. ثبت نقشه راه و مرور تصمیمات — مستندسازی
2. نهایی کردن تنظیمات عمومی، Workerها، Logging و قرارداد رابط DEX/KuCoin — **پیشنهادی**
3. بررسی منابع معتبر و سپس پیاده‌سازی مستقل SaucerSwap — **پیشنهادی**
4. بررسی منابع معتبر و سپس پیاده‌سازی مستقل NetSwap — **پیشنهادی**
5. بررسی مستندات جاری و سپس پیاده‌سازی مستقل KuCoin — **پیشنهادی**
6. پیاده‌سازی منطق مشترک آربیتراژ و اجرای Worker نخست در Simulation — **پیشنهادی**
7. اجرای همزمان Workerها و مدیریت منابع مشترک — **تست داخلی انجام شد؛ در انتظار بررسی مستقل**
8. تکمیل منطق ارسال معامله، کنترل شکست، وضعیت سفارش/تراکنش و بررسی مدیریت‌شده با تأیید جداگانه مالک — **تست داخلی انجام شد؛ در انتظار بررسی مستقل**
9. راهنمای نهایی کنترل و اجرای VPS — **پیشنهادی**

در هر مرحله، کدنویسی و تست‌های داخلی فقط در محیط آفلاین انجام شوند. ابزار تشخیص عملی صرفاً برای اجرای مالک روی VPS تولید شود و **خودکار اجرا نشود**.

## 7. پرسش‌های باز و تصمیمات معلق

- جزئیات بارگذاری Worker و امضای دقیق توابع؛ رابط مشترک و تعریف هر مسیر به عنوان Worker مستقل تأیید شده‌اند.
- جزئیات امضا و کیف پول Hedera، متناسب با حساب واقعی مالک.
- نوع سفارش KuCoin و کارمزد حساب در طراحی جدید.
- ترتیب اجرای دو سمت معامله، شکست یک سمت، بازیابی/آشتی وضعیت و رفتار فرصت بعدی.
- دامنه RELOAD و رفتار هنگام معامله در بخش 4.2 تأیید شد؛ امکان Telegram هنوز تعیین نشده است.
- روش تأیید ABI و آدرس‌های رسمی هر DEX و تعیین منابع قابل اتکا.
- نحوه مدیریت دسترسی IPv4/IPv6 در کد یا VPS بدون تحمیل تغییرات سیستمی.
- حد مجاز فعالیت‌های تشخیص دستی VPS با توجه به سیاست «عدم تست اینترنتی توسط عامل».

**قانون:** هیچ پرسش باز را با فرض خودسرانه نهایی نکنید. سؤال‌های مرتبط را هنگام رسیدن به همان بخش، کوتاه و با بیان تصمیمات قبلی از مالک بپرسید.

## 8. الگوی الزامی ثبت هر مرحله

برای هر مرحله تکمیل‌شده یا تصمیم جدید، رکورد زیر به انتهای «سوابق تغییرات» اضافه شود:

- **تاریخ و عنوان:**
- **موضوع و تصمیم تأییدشده مالک:** (با تفکیک از پیشنهاد)
- **محدوده و فایل‌های تغییرکرده:**
- **منبع داده فنی/ABI/آدرس‌ها:** (در صورت ارتباط؛ URL و تاریخ مشاهده)
- **کار پیاده‌سازی شده:**
- **تست‌های داخلی آفلاین و نتیجه:** (یا «اجرا نشده»)
- **نتیجه بررسی VPS توسط مالک:** (یا «انجام نشده»)
- **موارد باز و محدودیت‌ها:**
- **وضعیت واقعی مرحله و اقدام بعد:**
- **Commit / مرجع GitHub:** (اگر وجود دارد)

## 9. سوابق تغییرات

### 2026-12-07 — ثبت اولیه ROADMAP.md

- **تصمیم مالک:** ساختار درختی ساده بر پایه ربات Zilliqa پذیرفته شده؛ مخزن `elvito2808/Bot-Arbitrage` ایجاد شده است. تست‌های توسعه صرفاً آفلاین و مربوط به ارتباط داخلی برنامه‌اند. تحقیق و اعتبارسنجی اطلاعات واقعی قراردادها الزامی است. محدودیت‌های شبکه ایران/VPN/VPS باید لحاظ شوند. سند نقشه راه باید پیوسته به‌روز شود و هر گفتگوی جدید ابتدا آن را بخواند.
- **تغییر مستند:** ایجاد همین `ROADMAP.md`؛ بدون کد اجرایی و بدون تست.
- **وضعیت:** تنها طراحی و قوانین ثبت شده‌اند؛ هیچ ماژولی در مخزن جدید اجرا یا تأیید نشده است.
- **اقدام بعد:** تعیین جزئیات طراحی مرتبط با تنظیمات و هسته مشترک، پس از پاسخ‌های مالک.

### 2026-12-07 — تأیید پنج تصمیم Workerها

- **تصمیم مالک:** ۱=A، ۲=تأیید، ۳=B، ۴=B، ۵=تأیید؛ شرح قطعی در بخش 4.1.
- **فایل تغییرکرده:** ROADMAP.md؛ بدون کد اجرایی.
- **تست داخلی و VPS:** انجام نشده.
- **موارد باز:** جزئیات رابط‌ها و تنظیمات عمومی و Logging (تصمیمات بعدی در بخش 4.2).
- **اقدام بعد:** تکمیل طراحی تنظیمات عمومی و Logging با مالک.

### 2026-12-07 — تصمیمات ۶ تا ۱۱

- مالک ۶ تا ۱۰ را تأیید کرد و برای ۱۱ مدل واقعی Logging ربات Zilliqa را برای هر Worker خواست.
- فایل تغییرکرده: ROADMAP.md؛ منابع Logging مرجع به صورت خواندنی بررسی شدند.
- هیچ کد اجرایی، تست داخلی یا تست اینترنتی انجام نشد.
- اقدام بعد: تعیین تفکیک فایل‌های لاگ و طراحی رابط مشترک DEX/KuCoin.

### 2026-12-07 — تصمیم ۱۲: تفکیک Logging

- مالک گزینه B را تأیید کرد: فایل‌های مستقل عمومی، خطا و معامله برای هر Worker در پوشه اختصاصی.
- فایل تغییرکرده: ROADMAP.md؛ هیچ کد یا تستی اجرا نشده است.
- اقدام بعد: طراحی رابط مشترک DEX و KuCoin و سپس بررسی مستقل هر سرویس.

### 2026-12-07 — تأیید تصمیمات ۱۳ تا ۱۶

- مالک هر چهار پیشنهاد رابط مشترک، خروجی DEX، خروجی KuCoin و ارزش ثابت ارزهای پایدار را تأیید کرد.
- فایل تغییرکرده: ROADMAP.md؛ هیچ کد اجرایی یا تست داخلی/اینترنتی انجام نشده است.
- اقدام بعد: بررسی اختصاصی SaucerSwap، منابع رسمی قراردادها و تصمیمات باز Hedera.


### 2026-12-07 — SaucerSwap discovery and source audit (design-only; no owner decisions added)

- **Owner-approved scope preserved:** Hedera mainnet / SaucerSwap V1 / HBAR worker, 10,000 HBAR initial size, 0.15 USDT threshold, bidirectional price estimation, independently configurable worker, 5-second quote validity, 10-second check interval, 30-second transaction wait, manual reload, Zilliqa-derived per-worker logs, Simulation without transaction/approve/signing. Existing rules and settings are unchanged.
- **Source review (2026-12-07):** Official SaucerSwap contract list https://docs.saucerswap.finance/developers/contracts.md identifies mainnet Factory 0.0.1062784, CURRENT V1 RouterV3 0.0.3045981, WHBAR token 0.0.1456986, WhbarHelper 0.0.5808826, and deprecated V1 routers 0.0.1461860 and 0.0.1062787. SaucerSwap read-only quote docs https://docs.saucerswap.finance/developers/v1/swap/swap-quote.md define getAmountsIn/getAmountsOut; pool validation https://docs.saucerswap.finance/developers/v1/liquidity/check-if-a-pool-exists.md uses Factory.getPair. Official WHBAR safety warning https://docs.saucerswap.finance/developers/whbar/overview.md requires avoiding direct WHBAR contract interactions/open allowances. Hedera JSON-RPC source https://github.com/hiero-ledger/hiero-json-rpc-relay supports mainnet chain ID 295.
- **Previous project comparison:** https://github.com/elvito2808/Arbitrage-multi-Dex/blob/main/arb_dex/pools.py contains a historic WHBAR/USDC fixed pool, candidate 0x token/pool/router/factory addresses and 8/6 decimal assumptions. These are NOT approved values for the new repository until independently reconciled against authoritative current IDs, Mirror Node metadata and current deployed bytecode/ABI. https://github.com/elvito2808/Arbitrage-multi-Dex/blob/main/arb_dex/README.md describes fixed-route V1 reserve formulas, fees and cost safeguards, for selective review only.
- **Zilliqa logging source:** https://github.com/elvito2808/arbitragebot/blob/HEAD/main_bot.py establishes INFO console/rotating logs with trade/error separation; https://github.com/elvito2808/arbitragebot/blob/HEAD/logging_utils.py provides error counters. Adapt only the reporting and logging pattern to logs/<worker>/, not old trading or retry behavior.
- **Open for owner:** whether wallet holds native HBAR vs WHBAR; which stablecoin HTS ID; fixed direct V1 pool choice and pool address; wallet key type and signing route (never disclose private key); allowance/association strategy; slippage/deadline policy and safe transaction preparation; fee estimation and manual VPS diagnostic boundary. Whether to use an ECDSA key with local offline signing or an alternative is not yet determined.
- **Changes:** ROADMAP.md discovery record only. No source code, ABI or secrets added.
- **Offline tests:** not run. **VPS by owner:** not run. **Trades:** not authorized.
- **Status:** SaucerSwap design discovery; technical validation and owner decisions pending. **Next:** obtain owner choices, finish contract/ABI/HTS verification, then request explicit implementation authorization.

### 2026-12-08 — تأیید مالک و بررسی طراحی SaucerSwap

- **تصمیم‌های تأییدشده مالک:** در HashPack موجودی معاملاتی HBAR بومی است. پروتکل SaucerSwap V1 و RouterV3 شبکه اصلی با شناسه `0.0.3045981` انتخاب شدند. جفت اولیه HBAR/USDC و جفت داخلی استخر WHBAR/USDC است. استخر ثابت را مالک تعیین می‌کند. تبدیل HBAR در مسیر مبادله بر عهده Router سازگار است. اعطای Allowance مستقیم از والت به قرارداد WHBAR ممنوع است. قابلیت افزودن SaucerSwap V2 در آینده حفظ شود و پروتکل SaucerSwap V3 خارج از دامنه فعلی است. مرجع تأیید مالک [بخش ۴ گفتگوی آغاز بررسی SaucerSwap](chatgpt-conversation://6b1630e2-8144-83eb-af4f-30eda3ad9fb2).
- **USDC و استخر، یافته فنی در 2026-12-08:** [Circle](https://www.circle.com/multi-chain-usdc/hedera) شناسه USDC بومی Hedera را `0.0.456858` اعلام می‌کند. [فهرست رسمی استخرهای V1](https://api.saucerswap.finance/pools) با [طرح داده مستند](https://docs.saucerswap.finance/developers/v1/liquidity/fetch-all-pools.md) استخر `0.0.1462797` و توکن LP `0.0.1462798` را برای USDC با ۶ رقم اعشار و WHBAR `0.0.1456986` با ۸ رقم اعشار نشان می‌دهد. [GeckoTerminal](https://www.geckoterminal.com/hedera-hashgraph/pools/0xdb34c1ef944883f0e5a2fc18b6c1978b088bd31d) آدرس EVM استخر را `0xdb34c1ef944883f0e5a2fc18b6c1978b088bd31d` گزارش می‌کند که با مخزن پیشین سازگار است. استفاده از این توکن و استخر ثابت مشخص در Bot-Arbitrage نیازمند تأیید مالک است.
- **Router و ABI، یافته فنی در 2026-12-08:** [فهرست استقرار](https://docs.saucerswap.finance/developers/contracts) `0.0.3045981` را Router فعلی V1 معرفی می‌کند. برای خرید مقدار ثابت HBAR، ABI مستند `swapTokensForExactETH(uint256,uint256,address[],address,uint256)` با مسیر USDC→WHBAR است و Router به گیرنده HBAR بومی می‌پردازد. برای فروش مقدار ثابت HBAR، `swapExactETHForTokens(uint256,address[],address,uint256)` تابع payable با مسیر WHBAR→USDC است. هر دو `uint256[]` برمی‌گردانند. برای قیمت حجم ثابت به‌ترتیب `getAmountsIn(uint256,address[])` و `getAmountsOut(uint256,address[])` مستندند. خرید به Allowance توکن USDC برای Router نیاز دارد و دریافت USDC به association حساب مقصد نیاز دارد. منابع [خرید HBAR](https://docs.saucerswap.finance/developers/v1/swap/swap-tokens-for-hbar.md)، [فروش HBAR](https://docs.saucerswap.finance/developers/v1/swap/swap-hbar-for-tokens.md)، [Quote](https://docs.saucerswap.finance/developers/v1/swap/swap-quote.md) و [هشدار WHBAR](https://docs.saucerswap.finance/developers/whbar/overview.md).
- **محدوده و نتیجه:** فقط ROADMAP.md. صحت امضاهای توابع موردنیاز و سازگاری HBAR در سطح مستندات رسمی مشخص شد. ABI کامل متناظر با بایت‌کد مستقر و تطبیق مستقل EVM/شناسه استخر از اکسپلورر تأیید نشد. خواندن فراداده عمومی Mirror Node با 403 مواجه شد؛ هیچ فراخوانی RPC، تست داخلی، بررسی عملی VPS یا تراکنش اجرا نشد.
- **موارد باز و اقدام بعد:** تأیید شناسه توکن و استخر ثابت، نوع کلید و مسیر امضا برای HashPack، سیاست Allowance و association، سقف slippage و deadline، سیاست تخمین هزینه و ذخیره HBAR، پیگیری نتیجه نامشخص پس از ۳۰ ثانیه و دامنه بررسی دستی مالک روی VPS. قرارداد لاگ هر Worker طبق بخش 4.2 مبناست؛ جزئیات INFO و DEBUG در طراحی تکمیل شود. اجرای Normal و شروع پیاده‌سازی نیازمند تأیید جداگانه است.


### 2026-12-08 — تصمیمات مالک ۱۷ تا ۲۶ SaucerSwap

- ۱۷: USDC `0.0.456858` و استخر ثابت WHBAR/USDC `0.0.1462797` با آدرس EVM نامزد ثبت‌شده در بخش قبل، مورد انتخاب مالک هستند؛ انتخاب مالک جایگزین اعتبارسنجی مستقل آدرس نیست. مشخصات قابل تنظیم.
- ۱۸: خرید و فروش دقیق حجم HBAR هر Worker؛ مقدار USDC تابع quote واقعی.
- ۱۹: امضای خودکار روی VPS با secret محلی `.env`؛ ۲۰: نوع کلید حساب HashPack برای مالک نامشخص است؛ مسیر امضا تا شناسایی نوع کلید باز می‌ماند. هیچ secret درخواست یا ثبت نشود.
- ۲۱: Allowance محدود با سقف قابل تنظیم، نه نامحدود؛ مقدار سقف باز است. ۲۲: Token Association خودکار فقط در Normal مجاز پس از بررسی نیاز؛ Simulation بدون امضا یا تغییر وضعیت.
- ۲۳: Slippage درصد ثابت و قابل تنظیم، نه پویا؛ مقدار اولیه باز است. ۲۴: deadline ۳۰ ثانیه قابل تنظیم، مستقل از انتظار receipt. ۲۵: تخمین هزینه قبل از معامله با سقف قابل تنظیم؛ شکست تخمین مانع معامله است؛ مقدار سقف باز است. ۲۶: ذخیره اولیه ۱۰ HBAR قابل تنظیم و غیرقابل مصرف برای حجم معامله.
- **توضیح مالک:** خطاهای 403 را ناشی از محدودیت‌های ایران/تحریم/VPN می‌داند. مطابق سیاست بخش ۲، خطا به تنهایی نقص کد نیست؛ علت هر مورد بدون شواهد مستقل قطعی نیست. بررسی عملی فقط توسط مالک روی VPS؛ داده تأییدنشده حدس زده نشود.
- **محدوده:** فقط ROADMAP.md؛ هیچ کد، ABI، secret، تست داخلی، تست اتصال یا معامله انجام نشده است. Normal هنوز مجاز نیست.
- **موارد باز:** شناسایی نوع کلید بدون افشای secret، اعتبارسنجی مستقل ABI و آدرس استخر، مقادیر اولیه allowance/slippage/fee cap، جزئیات logging و receipt؛ سپس تأیید نهایی طراحی و مجوز جداگانه پیاده‌سازی.


### 2026-12-08 — تصمیمات تکمیلی مالک ۲۷ تا ۲۹ SaucerSwap

- ۲۷: سقف Allowance اولیه 5000 USDC، محدود و قابل تنظیم.
- ۲۸: Slippage ثابت اولیه 0.01%، قابل تنظیم؛ تضمین سود نهایی نیست.
- ۲۹: سقف هزینه هر تراکنش 1 HBAR، قابل تنظیم؛ تخمین پیش از معامله و عدم معامله در صورت شکست تخمین طبق تصمیم ۲۵.
- نوع کلید HashPack همچنان نامشخص است. پیشنهاد پشتیبانی از هر دو نوع ECDSA و ED25519 با تشخیص خودکار هنوز تأیید صریح مالک ندارد؛ مسیر امضا باز است و نیازمند بررسی سازگاری SDK/JSON-RPC است.
- فقط ROADMAP.md تغییر کرد؛ هیچ کد، ABI، تست داخلی، اتصال واقعی یا معامله انجام نشد. بررسی VPS انجام نشده و Normal مجاز نیست.
- اقدام بعد: تعیین تکلیف مسیر امضا، اعتبارسنجی ABI و استخر، تکمیل طراحی receipt و Logging و اخذ مجوز پیاده‌سازی.


### 2026-12-08 — تأیید نهایی تصمیم ۲۰ (نوع کلید HashPack)

- مالک صریحاً پشتیبانی از هر دو نوع ECDSA و ED25519 همراه با شناسایی خودکار را تأیید کرد؛ این تصمیم جایگزین وضعیت معلق تصمیم ۲۰ است.
- امضای خودکار متناسب با نوع کلید و حساب؛ secret فقط محلی در .env، بدون افشا در لاگ یا GitHub. Simulation بدون امضا. در صورت ناسازگاری، Worker اجازه معامله ندارد و خطای واضح گزارش می‌شود.
- سازگاری فنی مسیرهای SDK و JSON-RPC، قالب کلید و تشخیص قابل اعتماد هنوز باید از منابع معتبر بررسی شود؛ تأیید مالک به معنی تأیید پیاده‌سازی نیست.
- فقط ROADMAP.md؛ هیچ کد، ABI، تست داخلی، تست اتصال یا معامله انجام نشده است. بررسی VPS انجام نشده؛ Normal مجاز نیست.
- اقدام بعد: تکمیل اعتبارسنجی قراردادها و طراحی قیمت، نقدینگی، receipt و Logging؛ سپس اخذ تأیید نهایی طراحی و مجوز پیاده‌سازی.


### 2026-12-08 — تکمیل پیشنهاد طراحی SaucerSwap (در انتظار تأیید مالک)

- رویه پیشنهادی: JSON-RPC قابل تنظیم برای خواندن و Hiero Python SDK برای اجرای بومی هر دو نوع کلید؛ منابع https://github.com/hiero-ledger/hiero-sdk-python/blob/main/docs/sdk_users/running_examples.md و https://github.com/hashgraph/hedera-sdk-reference/blob/main/reference/cryptography/PrivateKey.md و https://github.com/hashgraph/hedera-docs/blob/main/skill.md (مشاهده 2026-12-08). SDK نمونه‌های contract execute، allowance و association دارد؛ نسخه دقیق، تشخیص کلید خام مبهم با تطبیق public key حساب، هزینه کل تراکنش و رفتار retry نیازمند بررسی هستند. تبدیل ۱۸ رقم RPC به ۸ رقم tinybar در مرزها الزامی است؛ ABI توکن‌ها مستقل است.
- پیشنهاد ۳۰: quote مستقیم Router برای حجم ثابت در دو جهت، ذخایر استخر ثابت برای گزارش و اعتبارسنجی، تطبیق Factory.getPair و token0/token1؛ هزینه استخر و اثر حجم دوباره کسر نشود؛ هزینه شبکه جداگانه با قیمت مرجع مشخص به USDC تبدیل شود؛ بررسی هزینه‌های اضافی HTS و هزینه approve/association پیش از معامله.
- پیشنهاد ۳۱: ثبت شناسه تراکنش پیش از ارسال، SUCCESS/FAILED/UNKNOWN، انتظار ۳۰ ثانیه و منع ارسال جدید تا تعیین تکلیف UNKNOWN؛ گزارش receipt و هزینه واقعی در صورت دسترسی، عدم فرض موفقیت از submission؛ retry خودکار با شناسه جدید ممنوع در وضعیت نامشخص.
- پیشنهاد ۳۲: INFO و DEBUG طبق نمونه Zilliqa برای هر Worker؛ گزارش آدرس عمومی، نوع کلید، اتصال، ABI، موجودی، ذخایر، quote، هزینه، شناسه و نتیجه؛ عدم افشای secret؛ فایل‌های مصوب مستقل.
- محدودیت: ABI کامل مستقر و تطبیق مستقل EVM استخر هنوز تأیید نشده‌اند؛ تحقیق مستندات SDK اثبات اجرای عملی نیست. پیش از ورود داده واقعی به کد، منابع معتبر لازم است؛ در صورت عدم امکان، بخش وابسته مسدود بماند. هیچ تست شبکه یا تراکنش انجام نشد. فقط ROADMAP.md تغییر کرد. تصمیم‌های ۳۰ تا ۳۲ و مجوز پیاده‌سازی هنوز اخذ نشده‌اند.


### 2026-12-08 — تأیید مالک تصمیمات ۳۰ تا ۳۲

- ۳۰: دریافت quote واقعی حجم ثابت از Router در هر دو جهت، ذخایر استخر ثابت، محاسبه جداگانه هزینه شبکه و منع کسر دوباره کارمزد استخر.
- ۳۱: ثبت شناسه تراکنش، انتظار ۳۰ ثانیه، وضعیت SUCCESS/FAILED/UNKNOWN و منع ارسال مجدد تا تعیین تکلیف نتیجه نامشخص.
- ۳۲: گزارش INFO و DEBUG مطابق الگوی واقعی Zilliqa و فایل‌های مستقل هر Worker، بدون secret.
- همه تصمیمات مطرح‌شده طراحی SaucerSwap تا شماره ۳۲ تأیید شده‌اند. مجوز پیاده‌سازی و Normal هنوز صادر نشده است. اعتبارسنجی مستقل ABI مستقر، آدرس EVM استخر، نسخه SDK و تخمین هزینه هنوز باز است.
- فقط ROADMAP.md؛ هیچ کد، تست داخلی، تست اتصال یا معامله انجام نشده است. VPS بررسی نشده است.


### 2026-12-08 — مجوز جامع پیاده‌سازی SaucerSwap

- مالک تکمیل اعتبارسنجی فنی، پیاده‌سازی، تست داخلی آفلاین، رفع خطا و ثبت نهایی در GitHub را صریحاً مجاز کرد. تصمیمات ۱۷ تا ۳۲ و سیاست‌های قبلی لازم‌الاجرا هستند.
- Normal، معاملات واقعی و تست اتصال اینترنتی توسط عامل همچنان ممنوع است. مخازن مرجع فقط خواندنی هستند.
- وضعیت: مجوز صادر شده؛ هنوز هیچ کد یا تستی در این مرحله تحویل نشده است. موارد فنی باز باید پیش از استفاده از داده‌های واقعی اعتبارسنجی شوند.

### 2026-12-08 — SAUCERSWAP-IMPL-001 — تشخیص فقط‌خواندنی و تست آفلاین

- تصمیمات مالک ۱۷ تا ۳۲ مبنای ماژول بودند. پیکربندی، ABI مستند، اعتبارسنجی Factory و استخر، قیمت‌گیری دوطرفه، گزارش موجودی و تخمین گس Relay در `dex/saucerswap/` اضافه شدند.
- تطبیق کلید مصنوعی ECDSA و ED25519 با کلید عمومی، ساخت تراکنش بدون امضا و بررسی سقف هزینه و ذخیره HBAR، و دفتر وضعیت پایدار تراکنش اضافه شدند. الگوی گردش فایل و جداسازی لاگ از نسخه Zilliqa گرفته شد.
- نتیجه داخلی: ۱۷ تست موفق در Linux با منع ساخت socket. هیچ فراخوانی عملی RPC، معامله، امضا، تأیید Allowance یا Association اجرا نشد. بررسی VPS مالک در انتظار اجراست.
- منبع، دستور آزمون، محدودیت‌ها و راهنمای مالک در [گزارش تحویل](project/evidence/saucerswap/SAUCERSWAP-IMPL-001.md) ثبت شده‌اند.
- وضعیت واقعی: تست داخلی انجام شد؛ ABI کامل مستقر و تطبیق مستقل EVM استخر تأیید نشده‌اند. تخمین گس Relay هزینه کامل اجرای بومی HTS را اثبات نمی‌کند. ارسال بومی و Normal غیرفعال‌اند. هیچ اتصال به NetSwap یا KuCoin اضافه نشد.


### 2026-12-08 — SAUCERSWAP-REVIEW-001: independent review and correction mission

- Reviewed `main` delivery `589ecf7b8e07101c89adbba2bb98dcc88cac6ffd` against authorized baseline `99129d63fe56aca7088a71543f989722a8e23201`: 2 forward commits, 0 behind, 19 changed files. Checked documentation, code, offline tests and read-only VPS diagnostic.
- 17 offline passing tests are Codex-recorded results; not independently re-executed by Project Agent 0. No external operational test or real transaction executed.
- **Decision:** offline foundation reviewed; full module is **NOT** accepted as final. Outstanding deployed ABI/pool alias corroboration, complete native/HTS costs, signing/submission/receipt adapter, Worker scheduling, manual RELOAD, shared interface and expanded offline integration evidence. Normal remains disabled.
- Independent review: [SAUCERSWAP-REVIEW-001](project/evidence/saucerswap/SAUCERSWAP-REVIEW-001.md). Authorized continuation command: [SAUCERSWAP-CORR-001](project/missions/SAUCERSWAP-CORR-001.md). Owner's existing development authorization is sufficient for technical corrections, but not live transactions or agent network tests.

### 2026-12-08 — SAUCERSWAP-CORR-001 — اصلاح چرخه Worker و اجرای بومی آزمایشی

- قرارداد باریک مقایسهٔ فرصت، Worker با زمان‌بندی ۱۰ ثانیه و تازه‌سازی موجودی ۳۰۰ ثانیه، فرمان دستی RELOAD و Simulation فقط‌خواندنی اضافه شدند. اجرای مستقیم Worker فاقد اتصال معاملاتی است.
- مسیر اجرایی قابل تزریق Hedera شامل تطبیق کلید با کلید عمومی مستقل، امضای مصنوعی ED25519 و ECDSA، پیش‌نیازهای USDC، کنترل هزینه و ذخیره HBAR، ثبت پایدار شناسه و هش قبل از ارسال و تأیید نتیجه تنها با رکورد اجماع سازگار است. UNKNOWN ارسال جدید را مسدود می‌کند.
- مسیر اجرایی به شواهد مستقل ABI و بایت‌کد، تطبیق شناسه‌ها و هزینه کامل عملیات بومی و HTS وابسته است. هزینه سفارشی نامعلوم یا غیرخالی، شواهد ناقص و نبود مجوز، مسیر را مسدود می‌کنند.
- آزمون داخلی آفلاین با منع ساخت socket اجرا شد. هیچ بررسی اتصال عملی، امضای واقعی، ارسال واقعی یا فعال‌سازی Normal انجام نشد. منابع، نتایج و گام‌های VPS در [گزارش اصلاح](project/evidence/saucerswap/SAUCERSWAP-CORR-001.md) ثبت شده‌اند.


### 2026-12-08 — SAUCERSWAP-REVIEW-002 — بررسی مستقل اصلاحات CORR-001

- تحویل Codex روی `main` با SHA `2cc67ff185bcfd096de69d5f555cc37e3632cd4c` مستقیماً بررسی شد؛ در مقایسه با checkpoint قبلی `3296f82210ed50360e664cee23048edeed1cec0d`، دو Commit جلو و صفر عقب و ۱۴ مسیر تغییر یافته وجود دارد.
- کدهای امضای مصنوعی ED25519/ECDSA، بستن راه ارسال مجدد هنگام UNKNOWN، محاسبات و محدودیت هزینه، پیش‌نیازهای HTS، زمان‌بندی Simulation و RELOAD، گزارش و دستور VPS بررسی شدند.
- **۳۴ تست موفق فقط طبق گزارش Codex هستند و توسط Project Agent 0 مستقلاً اجرا نشده‌اند.** هیچ تست شبکه یا معامله واقعی انجام نشده است.
- تصمیم: **پذیرش مشروط هسته آفلاین برای ادامه پروژه؛ بدون پذیرش نهایی تولیدی یا مجوز Normal.** ABI مستقر و آدرس EVM استخر، مشاهده واقعی هزینه‌ها و وضعیت HTS، ارائه‌دهنده بومی ارسال/رکورد اجماع و ادغام با KuCoin هنوز قابل تأیید نیستند.
- گام بعد: بررسی فقط‌خواندنی روی VPS توسط مالک، ثبت گزارش فاقد اطلاعات محرمانه و سپس بررسی اصلاحیه هدفمند بر اساس مشاهدات. [گزارش بررسی مستقل](project/evidence/saucerswap/SAUCERSWAP-REVIEW-002.md). هیچ مأموریت اجرایی جدید بدون داده فنی لازم آغاز نشده است.


### 2026-12-08 — تصمیم مالک: تعویق بررسی VPS و انتقال به NetSwap

- مالک مقرر کرد همه تست‌های VPS پس از اتمام همه مراحل توسعه ربات انجام شوند؛ این تصمیم زمان‌بندی قبلی بررسی پس از هر تحویل را تغییر می‌دهد، نه ممنوعیت تست آنلاین عامل.
- SaucerSwap: هسته آفلاین بررسی شده، ۳۴ تست موفق طبق گزارش Codex، نه اجرای مستقل. پذیرش تولیدی یا مجوز Normal صادر نشده است. آداپتور عملیاتی Hedera و رکورد اجماع، شواهد ABI/alias و هزینه‌های بومی/HTS و ادغام KuCoin باز می‌مانند. بخش‌های قابل پیاده‌سازی در یکپارچه‌سازی نهایی پیش از VPS تکمیل شوند؛ تأیید عملی فقط توسط مالک پس از همه مراحل.
- مرحله بعد: طراحی NetSwap/Metis در گفتگوی مستقل، مطالعه ROADMAP و مخازن مرجع فقط خواندنی، تحقیق منابع معتبر و تأیید تصمیمات طراحی قبل از کدنویسی. هیچ مأموریت کدنویسی NetSwap در این گفتگو آغاز نشد.


### 2026-12-08 — NETSWAP-DESIGN-001 — تأیید مالک تصمیمات ۳۳ تا ۳۹

- ۳۳: مسیر مستقیم و ثابت METIS/m.USDT؛ آدرس استخر و ABI مستقر هنوز نیازمند اعتبارسنجی مستقل هستند.
- ۳۴: والت EVM و امضای محلی خودکار؛ secret فقط در .env سرور؛ Simulation بدون امضا.
- ۳۵: سقف Allowance محدود 5000 m.USDT؛ ۳۶: Slippage ثابت 0.01%؛ ۳۷: deadline ۳۰ ثانیه؛ ۳۸: سقف هزینه هر تراکنش 0.01 METIS؛ ۳۹: ذخیره غیرقابل مصرف معاملاتی 1 METIS. همه مقادیر قابل تنظیم هستند.
- وضعیت: تصمیمات مالک تأیید شده؛ تحقیق ABI، آدرس استخر، decimals و کارمزد و تطبیق رابط مشترک هنوز باز است. مقادیر هزینه سیاست مالک هستند نه اندازه‌گیری شبکه. هیچ تست اتصال، معامله یا تغییر کد انجام نشده؛ Normal ممنوع و VPS پس از همه مراحل.
- اقدام بعد: تکمیل تحقیق مستندات و مخازن مرجع فقط خواندنی، سپس دستور جامع Codex با تست داخلی آفلاین و ثبت شواهد. فقط ROADMAP.md در این ثبت تغییر می‌کند.


### NETSWAP-IMPL-001 — آزادسازی مأموریت Codex
- دستور اجرایی در project/missions/NETSWAP-IMPL-001.md، commit 2682fb7023df4994f1e3d3075ff12c08192b2b55 ثبت شد.
- بررسی workers.py نشان داد رابط فعلی HbarWorker اختصاصی است؛ تطبیق حداقلی رابط و حفظ رفتار HBAR لازم است.
- اعتبارسنجی مستند ABI و آدرس‌ها و بررسی فایل‌های مرجع به عنوان پیش‌شرط اجباری مأموریت ثبت شد؛ هیچ ادعای تأیید نهایی استخر یا WMETIS وجود ندارد.
- وضعیت: آماده انتقال به Codex؛ پیاده‌سازی و تست هنوز انجام نشده؛ Normal غیرفعال؛ KuCoin آغاز نشده است.

### 2026-12-08 — NETSWAP-IMPL-001 — تحویل هسته آفلاین

- مسیر مستقیم و ثابت METIS/m.USDT، دو جهت ۵۰ METIS، آستانهٔ سود بیشتر از ۰٫۱۵ USDT، Allowance محدود، slippage، deadline، سقف هزینه و ذخیره مطابق تصمیمات ۳۳ تا ۳۹ پیاده‌سازی شدند.
- بررسی منبع رسمی NetSwap و Metis، شناسه شبکه ۱۰۸۸، Router/Factory اعلام‌شده، مسیر native METIS و فرمول feeRate را مشخص کرد. دسترسی مستقیم به سند ABI مستقر و صفحه اکسپلورر با ۴۰۳ پروکسی مسدود بود. آدرس نامزد استخر تأیید نشده است. پیکربندی بدون شواهد مستقل پذیرفته نمی‌شود.
- Worker مستقل METIS، Simulation، RELOAD، فایل‌های لاگ، پیش‌بررسی و امضای مصنوعی EVM، ثبت پایدار شناسه/nonce و تطبیق رسید اضافه شدند. تنظیماتی برای فعال‌سازی Normal متیس وجود ندارد. هیچ ماژول KuCoin افزوده نشد.
- تست‌های آفلاین با منع ساخت socket: baseline ۳۴، مجموعه NetSwap برابر ۱۱، مجموعه کامل ۴۵ موفق. هیچ بررسی اتصال عملی، VPS، انتقال یا تراکنش واقعی انجام نشد.
- موارد باز: تأیید ABI و هش بایت‌کد، استخر و رفتار توکن‌ها، ارائه‌دهنده هزینه قابل‌اتکای L1/L2 و دریافت رسید نهایی، ذخیرهٔ منابع مشترک و منبع بازار در یکپارچه‌سازی. بررسی VPS صرفاً توسط مالک و پس از همه مراحل. [گزارش تحویل](project/evidence/netswap/NETSWAP-IMPL-001.md)


### 2026-12-08 — NETSWAP-REVIEW-001 — بررسی مستقل و پذیرش مشروط هسته آفلاین
- مبنای تحویل `ed631eab1870417f1dc462633798ad8863bae47b` با SHA واقعی remote main مطابقت داشت؛ نسبت به checkpoint پیشین دو Commit جلو و صفر عقب و ۱۶ فایل تغییر یافته است.
- کد NetSwap، ABI، امضا و ثبت پایدار، چرخه Worker، RELOAD، main_bot، لاگ و تست‌ها به صورت مستقل و ایستا بازبینی شد. نتیجه ۴۵ تست صرفاً طبق گزارش Codex است و توسط Project Agent 0 مجدداً اجرا نشده است.
- پذیرش **مشروط هسته مستقل آفلاین NetSwap برای ادامه ترتیب توسعه**؛ نه پذیرش Production و نه تأیید Normal. ابزار اصلی هنوز provider قیمت بازار مقابل، سقف تضمین‌شده L1/L2، رسید و nonce معتبر و رزرو مشترک ندارد، پس اجرای معامله در آن غیرفعال است.
- شواهد ABI و استخر مستقر و رفتار واقعی توکن‌ها در مرحله نهایی فقط توسط مالک VPS بررسی می‌شوند؛ تکمیل رابط‌های مشترک در یکپارچه‌سازی نهایی انجام شود. SaucerSwap بدون تغییر. مرحله بعد: گفتگوی مستقل KuCoin. [بررسی مستقل](project/evidence/netswap/NETSWAP-REVIEW-001.md)


### 2026-12-08 — KUCOIN-DESIGN-001 / KUCOIN-IMPL-001
- مالک تصمیمات ۴۰ تا ۴۸ را تأیید کرد: Classic Spot، Level 50، REST fallback، کارمزد ثابت قابل تنظیم ۰٫۱٪، Limit FOK، slippage ۰٫۰۱٪، انتظار ۳۰ ثانیه و clientOid پایدار و منع تکرار، حجم خالص پس از کارمزد، IPv4 قابل تنظیم بدون تغییر سیستم‌عامل.
- دستور جامع انگلیسی [KUCOIN-IMPL-001](project/missions/KUCOIN-IMPL-001.md) در commit fccdfe201a3e85cdea603531d6947be94b45537d ثبت شد. تحقیق دقیق قراردادهای API و کد مرجع Zilliqa پیش‌شرط پیاده‌سازی است؛ وضعیت واقعی حساب و ارز کسر کارمزد هنوز تأیید عملی نشده‌اند. کارمزد ثابت سیاست تخمین است، نه اثبات هزینه واقعی.
- وضعیت: تأیید طراحی و آزادسازی مأموریت آفلاین؛ کد و تست جدید هنوز تحویل نشده‌اند. Normal غیرفعال؛ هیچ تست عملیاتی، معامله یا انتقال دارایی مجاز نیست. VPS فقط توسط مالک پس از تمام مراحل. SaucerSwap و NetSwap و موارد باز آنها محفوظ بمانند.
- اقدام بعد: اجرای Codex، تحویل GitHub و بررسی مستقل؛ سپس منطق مشترک آربیتراژ و Simulation.

### 2026-12-08 — KUCOIN-IMPL-001 — تحویل هسته آفلاین Classic Spot

- پیاده‌سازی تصمیمات ۴۰ تا ۴۸ شامل Level 50 مستقل دو نماد، REST fallback، عمق کامل و محاسبه Decimal، IPv4 محدود به کلاینت، موجودی فقط‌خواندنی، Simulation و RELOAD دستی است.
- Limit FOK و تطبیق مقدار خالص با کارمزد و شواهد fills روی پذیرندهٔ تزریقی آفلاین تست شدند. clientOid و قصد سفارش پایدارند؛ وضعیت نامعلوم یا غیرعادی ارسال دوباره را مسدود می‌کند. هیچ حمل‌کنندهٔ سفارش واقعی در فرمان‌های عملیاتی وجود ندارد.
- مستندات مستقیم KuCoin با خطای ۴۰۳ پروکسی در دسترس نبودند؛ schema و نمونه‌های رسمی Classic Spot از SDK رسمی بررسی شدند. تنظیم حساب، کسر کارمزد و عملکرد واقعی نیازمند بررسی فقط‌خواندنی مالک پس از تمام مراحل هستند.
- مجموعه کامل ۶۵ تست داخلی با منع ساخت socket اجرا شد. هیچ تست اتصال، VPS، سفارش، لغو یا انتقال واقعی انجام نشد. SaucerSwap و NetSwap و الزامات باز آنها محفوظ‌اند. منطق مشترک و رزرو مشترک آغاز نشدند. [گزارش تحویل](project/evidence/kucoin/KUCOIN-IMPL-001.md)


### 2026-12-08 — KUCOIN-REVIEW-001 — بررسی مستقل و پذیرش مشروط هسته آفلاین
- تحویل `f321e5b61d036c1502f32c7e09308bb9860abdb8` در GitHub مستقیماً بررسی شد؛ از checkpoint `d8b0ba68c6b0133a435b9c97ad2bb8f269954d0e` دو Commit جلو، صفر عقب و ۱۴ فایل تغییر یافته است. فایل‌های اجرایی DEX بدون تغییر.
- کد KuCoin، قراردادهای اتصال، قیمت‌گذاری، سفارش FOK تزریقی، ذخیره وضعیت نامعلوم، Worker، ابزار مالک و تست‌ها ایستا بررسی شدند. **۶۵ تست موفق فقط طبق گزارش Codex هستند و مستقلاً دوباره اجرا نشده‌اند.**
- تصمیم Project Agent 0: **پذیرش مشروط هسته مستقل آفلاین KuCoin فقط برای ادامه توسعه**؛ نه تأیید تولیدی و نه مجوز Normal یا سفارش واقعی. کمبودهای مرتبط با کارمزد واقعی حساب، قرارداد عملیاتی API، ادغام با Workerهای DEX، رزرو مشترک و اجرای چندمرحله‌ای معاملات باز مانده‌اند.
- مرحله بعد: طراحی و هماهنگی منطق مشترک آربیتراژ و Simulation نخستین Worker، با حفظ مسیر بدون تست آنلاین Agent و تعویق VPS تا پایان همه مراحل توسعه. هیچ مأموریت اجرایی مرحله بعد در این بررسی آزاد نشده است. [گزارش مستقل](project/evidence/kucoin/KUCOIN-REVIEW-001.md).


### 2026-12-08 — ARB-SIM-IMPL-001 — تأیید طراحی و آزادسازی مرحله ۶
- مالک تصمیمات ۴۹ تا ۵۲ را تأیید کرد: ۴۹ A نخستین Worker HBAR؛ ۵۰ A گزارش سود تخمینی با برچسب و بدون تأیید قابلیت اجرا؛ در نبود تخمین معتبر فقط مبلغ جزئی و هزینه نامعلوم؛ ۵۱ B استفاده از موجودی معتبر دوره‌ای بدون تازه‌سازی هنگام فرصت؛ ۵۲ A گزارش سود همراه دلیل کمبود موجودی.
- تصمیمات ۱ تا ۴۸ محفوظ؛ حجم HBAR 10000، METIS 50، سود strictly > 0.15 USDT، چرخه 10s، اعتبار 5s، موجودی 300s. منطق مشترک Decimal، دو جهت، حجم خالص، عدم کسر تکراری هزینه و ارزش ثابت ۱:۱. Simulation فقط‌خواندنی، Normal غیرفعال.
- وضعیت: تأیید طراحی و مجوز پیاده‌سازی آفلاین مرحله ۶؛ هنوز پیاده‌سازی یا تست جدید انجام نشده. مرحله ۷ و ۸ خارج از محدوده؛ موارد باز قبلی محفوظ؛ VPS فقط مالک پس از همه مراحل.
- مبنای طراحی 3e5322c9aae4b2308a024b50880ca23aed63569c. [دستور اجرایی انگلیسی Codex](project/missions/ARB-SIM-IMPL-001.md). اقدام بعد: تحویل Codex و بررسی مستقل.

### 2026-12-08 — ARB-SIM-IMPL-001 — تحویل مرحلهٔ ۶

- منطق مشترک Decimal و Worker یکپارچه HBAR با حجم اولیه ۱۰۰۰۰، آستانه strictly > ۰٫۱۵، چرخه ۱۰ ثانیه، اعتبار ۵ ثانیه، RELOAD دستی و مشاهدهٔ فقط‌خواندنی SaucerSwap و KuCoin اضافه شدند.
- سود دو سمت، قیمت و محدودیت بدترین سطح، هزینه‌ها و موجودی جداگانه گزارش می‌شوند. نبود شواهد کامل فقط مبلغ جزئی و دلیل هزینهٔ نامعلوم را نشان می‌دهد. کمبود موجودی سود محاسبه‌شده را حذف نمی‌کند. موجودی در شروع و هر ۳۰۰ ثانیه تازه می‌شود؛ هیچ خواندن اضافه هنگام فرصت رخ نمی‌دهد.
- آزمون آفلاین با منع ساخت socket: ۶۵ رگرسیون و ۱۹ تست جدید، ۸۴ موفق. بررسی وابستگی و diff انجام شد. هیچ تست عملیاتی، VPS، امضا، سفارش، تراکنش یا انتقال انجام نشد؛ Normal غیرفعال است.
- شواهد استقرار SaucerSwap، کارمزد بومی و HTS و سیاست حساب KuCoin، الزامات معوق NetSwap و نهایی‌سازی رسیدها محفوظ‌اند. Worker یکپارچهٔ METIS، رزرو مشترک و اجرای سفارش در این مرحله آغاز نشدند. [گزارش تحویل](project/evidence/arbitrage/ARB-SIM-IMPL-001.md)


### 2026-12-08 — ARB-SIM-REVIEW-001 — بررسی مستقل و پذیرش مشروط مرحله ششم
- SHA تحویل 562c7dabd3864d25e1a06e2a5b0ba5252d3ed611 از main تأیید شد؛ نسبت به checkpoint مجوز 44773e720f2d8bc844489c2d4dfeba4e05615016 دو Commit جلو، صفر عقب و ۱۱ فایل تغییر یافته.
- کد محاسبات مشترک، HBAR یکپارچه، قیمت‌گذاری و سفارش KuCoin، ورودی اجرا، تست‌ها و Logging به‌صورت ایستا بررسی شدند. ۸۴ تست موفق طبق گزارش Codex هستند؛ Project Agent 0 مستقلاً اجرا نکرده است.
- نتیجه: پذیرش مشروط هسته آفلاین مرحله ششم فقط برای ادامه طراحی مرحله هفتم. Normal غیرفعال؛ تأیید Production، کارمزد واقعی، استقرار، VPS و اجرای معاملات انجام نشده است. همه موارد باز SaucerSwap، NetSwap، KuCoin و حفاظت اجرای چندمرحله‌ای حفظ می‌شوند.
- [گزارش بررسی مستقل](project/evidence/arbitrage/ARB-SIM-REVIEW-001.md). مرحله هفتم در این گفتگو آغاز یا آزادسازی نشده است.


### 2026-12-08 — WORKER-COORD-DESIGN-001 / WORKER-COORD-IMPL-001 — تأیید و آزادسازی مرحله هفتم
- مبنا: 2462c1e012f117501f34d44fdbb0bea650933fc5؛ تصمیمات ۵۳ A Thread، ۵۴ Client/WS مشترک، ۵۵ B تخصیص پویا، ۵۶ A اولین درخواست معتبر، ۵۷ A همزمانی با کفایت منابع، ۵۸ رزرو اتمی، ۵۹ آزادسازی پس از تعیین تکلیف، ۶۰ A حافظه موقت، ۶۱ Snapshot مشترک، ۶۲ A RELOAD مشترک با تنظیمات مستقل، ۶۳ جداسازی خطا، ۶۴ A رزرو فقط در تست آفلاین، ۶۵ A لاگ مستقل، ۶۶ A پاک شدن رزرو موقت در Restart و بررسی عملیات نامشخص قبلی، همگی مصوب مالک.
- تصمیم ۶۰ و ۶۶: بدون پایگاه داده جدید رزرو؛ journalهای پایدار موجود حفظ شوند؛ وضعیت نامعلوم یا شواهد ناقص مانع مجوز اجرای بعدی است. حفاظت واقعی بین فرایندها و تطبیق نهایی چندمرحله‌ای هنوز تأیید نشده است. پیشنهاد اولیه asyncio با تصمیم ۵۳ جایگزین شد.
- محدوده: تکمیل Simulation METIS، Client و موجودی مشترک KuCoin، balance_manager.py، چرخه مستقل Workerها، RELOAD، Logging و تست رقابت واقعی مصنوعی. تصمیمات ۱ تا ۵۲ و موارد باز بررسی‌های قبلی محفوظ. Normal غیرفعال؛ هیچ امضا، سفارش، تراکنش، Approval یا انتقال واقعی مجاز نیست. VPS فقط مالک پس از تمام مراحل؛ مرحله هشتم خارج از محدوده.
- وضعیت: طراحی تأیید و مأموریت انگلیسی [WORKER-COORD-IMPL-001](project/missions/WORKER-COORD-IMPL-001.md) آزاد شد؛ هنوز کد و تست جدید انجام نشده است. اقدام بعد: اجرای Codex و تحویل برای بررسی مستقل Project Agent 0.


### 2026-12-08 — WORKER-COORD-IMPL-001 — تحویل آفلاین مرحلهٔ ۷

- تصمیمات ۵۳ تا ۶۶ در checkpoint مجوز `b14f40e263374a71059892913cef3ad4dd2ae59d` اجرا شدند. HBAR و METIS در دو Thread مستقل با KuCoin مشترک و RELOAD دستی کار می‌کنند. snapshot موجودی قابل‌مصرف حساب اختیاری است؛ کفایت گزارش‌شده تخصیص منابع را تضمین نمی‌کند.
- رزرو اتمی چندمنبعی و بررسی تزریقی journalها در تست آفلاین پوشش داده شدند. Simulation رزرو نمی‌کند. نتیجهٔ نامعلوم، جزئی یا timeout منابع رزروشدهٔ ارسال‌شده را آزاد نمی‌کند. رزرو حافظه‌ای با restart پاک می‌شود و شواهد ناکامل journal پذیرش آینده را مسدود می‌کند.
- ۸۴ رگرسیون و ۲۱ تست جدید با منع ساخت socket موفق بودند. Normal غیرفعال است. هیچ تست اتصال، VPS، امضای واقعی، سفارش، Approval، تراکنش یا انتقال انجام نشد.
- ABI و alias مستقر SaucerSwap، هزینهٔ بومی و HTS، استخر و ABI مستقر و کران هزینهٔ L1/L2 در NetSwap، سیاست کارمزد واقعی KuCoin و نهایی‌سازی رسید و تسویه باز هستند. بازیابی معتبر بین بازارها و اتصال به پذیرش اجرا برای مرحلهٔ ۸ محفوظ است. مرحلهٔ ۸ آغاز نشده است.
- وضعیت: تست داخلی انجام شد. اقدام بعد بررسی مستقل Project Agent 0 با [گزارش تحویل، مسیرهای تغییر و ماتریس پذیرش](project/evidence/coordination/WORKER-COORD-IMPL-001.md) است. اجرای فقط‌خواندنی VPS فقط توسط مالک پس از تمام مراحل.


### 2026-12-08 — WORKER-COORD-REVIEW-001 — بررسی مستقل مرحله هفتم
- SHA واقعی شاخه main با تحویل 5aaf2498a5dfd5e6129ba3c1ee37a9e2996264ff تطبیق داده شد؛ دو Commit جلوتر از مجوز، صفر عقب و ۱۲ مسیر تغییر یافته. کد Workerهای HBAR/METIS، KuCoin مشترک، مدیر رزرو، منطق آربیتراژ، NetSwap و تست‌ها به‌صورت ایستا بررسی شدند.
- ۱۰۵ تست موفق و پوشش ۲۰ معیار پذیرش **طبق گزارش Codex و شواهد مخزن** هستند؛ Project Agent 0 مجدداً تست‌ها را اجرا نکرده است.
- نتیجه بررسی: هسته آفلاین برای **پذیرش مشروط مالک** پیشنهاد می‌شود. تصمیم نهایی مالک هنوز دریافت نشده؛ هیچ پذیرش تولیدی، مجوز Normal یا آزادسازی مرحله هشتم صادر نشده است.
- رزرو حافظه‌ای فقط در یک فرایند است؛ بررسی journal فعلاً قراردادی تزریقی است و اتصال بازیابی/تطبیق/پذیرش به معاملات واقعی برای مرحله هشتم باز می‌ماند. تمام شواهد استقرار و کارمزد و رسیدهای قبلی نیز باز هستند. VPS فقط مالک پس از اتمام مراحل.
- [گزارش مستقل انگلیسی](project/evidence/coordination/WORKER-COORD-REVIEW-001.md).


### 2026-12-08 — WORKER-COORD-ACCEPT-001 — پذیرش مشروط مالک مرحله هفتم
- تصمیم ۶۷ A: مالک هسته آفلاین مرحله هفتم را با حفظ تمامی محدودیت‌های WORKER-COORD-REVIEW-001 پذیرفت. Checkpoint ID: CP-WORKER-COORD-ACCEPT-001.
- تحویل 5aaf2498a5dfd5e6129ba3c1ee37a9e2996264ff؛ بررسی مستقل 9d0b9b6c8704f41129362faee81227067e78e938. ۱۰۵ تست طبق گزارش Codex، بدون اجرای مجدد مستقل.
- Normal غیرفعال؛ رزرو حافظه‌ای تک‌فرایندی، اتصال واقعی journal و بازیابی و تسویه چندبازاری و تمامی شواهد باز قبلی محفوظ. VPS فقط مالک پس از پایان همه مراحل؛ هیچ عملیات واقعی مجاز نیست.
- اقدام بعد: انتقال به گفتگوی مستقل طراحی مرحله هشتم، تصمیمات جدید از ۶۸. مرحله هشتم در این پذیرش آغاز یا آزاد نشده است. [ثبت پذیرش مالک](project/evidence/coordination/WORKER-COORD-ACCEPT-001.md).


## Stage 8 — ARB-EXEC-DESIGN-001 / ARB-EXEC-IMPL-001

Owner decisions 68–85 approved; binding detailed policy and W01–W15 in [Codex mission](project/missions/ARB-EXEC-IMPL-001.md). Targeted design reviews: [01](project/evidence/execution/ARB-EXEC-REVIEW-01.md), [02](project/evidence/execution/ARB-EXEC-REVIEW-02.md), [03](project/evidence/execution/ARB-EXEC-REVIEW-03.md). CP-ARB-EXEC-REL-001 authorizes offline implementation only. Remaining relevant source/test-body inspection is W01 before editing; no exhaustive audit claimed. Preserve all prior decisions and open evidence. Normal disabled; no live or VPS tests, real signing, orders, approvals, transactions or transfers. Owner VPS read-only checks after development; explicit separate activation approval required. Delivery and independent acceptance pending.

### 2026-12-08 — ARB-EXEC-IMPL-001 — تحویل آفلاین مرحلهٔ ۸

- checkpoint مجوز `CP-ARB-EXEC-REL-001` با SHA `0608c894e8366a2b618da49d1a23e3a72a7be60c`. در اجرای تزریقی هر چهار جهت، DEX نخست است. پیش‌نیازها، swap و سفارش‌های FOK در journal موجود KuCoin با یک شناسهٔ معامله پیوند دارند. رزرو هر دو سمت، هزینه‌ها و ذخیرهٔ محافظت‌شده اتمی و حافظه‌ای است.
- نتیجهٔ نامعلوم تنها با همان شناسه بررسی می‌شود. تکمیل یا تلاش بعدی پس از نتیجهٔ قطعی، با مقدار خالص باقیمانده و کران قیمت و زیان انجام می‌شود. زیان محاسبه‌شدهٔ مجاز هر Worker پیش‌فرض ۰٫۱۵ USDT است؛ بیشینهٔ پیش‌فرض تلاش مجدد سه بار. نتیجهٔ ناقص سود تحقق‌یافته تولید نمی‌کند. RELOAD تا تعیین تکلیف تنظیمات جاری را حفظ می‌کند.
- ۱۰۵ رگرسیون و ۳۵ تست مرحلهٔ ۸، مجموعاً ۱۴۰ تست، با منع `socket` و `socketpair` موفق شدند. آزمون زنجیره و سفارش با ارائه‌دهندگان مصنوعی انجام شد. هیچ آزمایش شبکه، VPS، امضای واقعی، سفارش، تأیید، تراکنش یا انتقال انجام نشد.
- راه‌اندازی مجدد ارسال خودکار ندارد. سوابق قدیمی فاقد پیوند، journal ناخوانا یا شواهد ناقص پذیرش را می‌بندند. قفل اجرای محلی به میزبان و فضای نام فایل مشترک محدود است. وضعیت نیمه‌تمام نیاز به تعیین تکلیف معتبر دارد.
- ABI/alias مستقر و شواهد HTS/Hedera، ABI و استخر Metis و هزینهٔ کامل L1/L2، سیاست کارمزد و صفحه‌بندی واقعی KuCoin، رکوردهای نهایی و شواهد حساب و VPS مالک تأیید نشده‌اند. Normal غیرفعال است. گام بعد بررسی مستقل Project Agent 0 و تصمیم مالک است. [گزارش تحویل مرحلهٔ ۸](project/evidence/execution/ARB-EXEC-IMPL-001.md)


### 2026-12-08 — ARB-EXEC-REVIEW-001 — بررسی مستقل مرحله هشتم
- تحویل 26e04f32c12dd49a496248e2af413fab45398d7d، دقیقاً ۲ Commit جلوتر از Checkpoint مجوز؛ ۲۱ مسیر تغییر یافته. ۱۴۰ تست آفلاین طبق گزارش Codex است و مستقل بازاجرا نشده.
- نتیجه: CORRECTION REQUIRED؛ پذیرش مالک هنوز صادر نشده. B01: در پایان معامله صرفاً وجود موجودی تازه بررسی می‌شود، اما تطبیق معتبر تغییرات دارایی و هزینه‌ها با مستندات قطعی پیش از COMPLETE و آزادسازی رزرو انجام نمی‌شود. بررسی‌های R02–R04 درباره جلوگیری از تکرار nonce، ارزش‌گذاری هزینه واقعی و تست‌های منفی تکمیلی لازم‌اند.
- [گزارش مستقل](project/evidence/execution/ARB-EXEC-REVIEW-001.md). مأموریت اصلاحی پیشنهادی ARB-EXEC-CORR-001، منوط به آزادسازی. Normal غیرفعال و تمامی شواهد استقرار/هزینه/VPS همچنان باز هستند.


### 2026-12-08 — ARB-EXEC-CORR-001 — آزادسازی اصلاحیه مرحله هشتم
- تصمیم ۸۶ A مالک: اصلاحیه آفلاین B01 و R02–R04 با حفظ تمامی محدودیت‌ها تأیید شد. مبنا: `909ea34a028b82f32d2dd03418929202ac3a1be5`.
- Checkpoint: `CP-ARB-EXEC-CORR-REL-001`. [مأموریت جامع انگلیسی Codex، W01–W06](project/missions/ARB-EXEC-CORR-001.md). حفظ ۱۴۰ سناریوی رگرسیون و ثبت شواهد اصلاح الزامی است.
- وضعیت: مجوز اصلاح آفلاین صادر شد؛ پذیرش مرحله هشتم و فعال‌سازی Normal صادر نشده‌اند. تمامی محدودیت‌ها و شواهد باز قبلی محفوظ؛ VPS فقط مالک پس از توسعه. اقدام بعد: تحویل Codex و بررسی مستقل.

### 2026-12-08 — ARB-EXEC-CORR-001 — تحویل اصلاح آفلاین مرحلهٔ ۸

- تصمیم ۸۶ A در checkpoint `CP-ARB-EXEC-CORR-REL-001` اجرا شد. B01 با مشاهدهٔ پایدار قبل از هر ارسال و تطبیق تغییرات منتسب به عملیات، held، فعالیت مستقل و موجودی نهایی در journal موجود پوشش داده شد. بدون شواهد کافی نتیجهٔ نهایی و آزادسازی ثبت نمی‌شوند.
- R02: مسیر مستقل و مسیر یکپارچه از فضای nonce مشترک در journal متیس استفاده می‌کنند. nonce معتبر به کیف‌پول، زنجیره و بلوک وابسته است؛ هش متفاوت نمی‌تواند nonce قبلی را دوباره مصرف کند. R03: واحد هزینهٔ واقعی و منبع، زمان و کیفیت ارزش‌گذاری جدا ثبت می‌شوند؛ کران هزینه سود دقیق تحقق‌یافته نیست.
- R04: ۱۴۰ تست مبنا و ۱۳ تست اصلاحی، مجموعاً ۱۵۳ تست، با منع `socket` و `socketpair` موفق شدند. سناریوهای قبلی حفظ و fixtureهای موجودی ثابت برای اثبات تغییرات منتسب اصلاح شدند.
- وضعیت: اصلاح آفلاین تحویل شد؛ در انتظار بررسی مستقل Project Agent 0 و پذیرش مالک. Normal غیرفعال است. شواهد واقعی استقرار، حساب، هزینه، تطبیق، انحصار میان میزبان‌ها و بررسی فقط‌خواندنی VPS مالک باز هستند. عملیات واقعی یا مرحلهٔ دیگری آغاز نشد. [گزارش تحویل اصلاحیه](project/evidence/execution/ARB-EXEC-CORR-001.md)


### 2026-12-08 — ARB-EXEC-CORR-REVIEW-001 — بررسی مستقل اصلاحیه مرحله هشتم
- تحویل SHA `7d7009e5d165f535598a1f1e8680e7bff9b56627` مطابق `main`؛ دو Commit جلوتر از مجوز اصلاحیه و صفر عقب؛ ۱۴ فایل تغییر کرده‌اند.
- ۱۵۳ تست آفلاین با منع socket طبق گزارش Codex (۱۴۰ سناریوی پیشین و ۱۳ تست جدید)؛ Project Agent 0 تست‌ها را مستقلاً اجرا نکرده است.
- بررسی ایستای B01 و R02–R04: قرارداد انتساب گردش موجودی و تسویه پایدار، حفاظت nonce مشترک، تمایز ارزش‌گذاری کران‌دار و دقیق و تست‌های خطا در کد موجودند. **پیشنهاد پذیرش مشروط هسته آفلاین**، منوط به تصمیم ۸۷ مالک.
- تأیید واقعی منبع گردش و انتساب حساب، استقرار/ABI/HTS، هزینه‌های Hedera و L1/L2، رفتار و کارمزد KuCoin، مالکیت میان میزبان‌ها، وضعیت journalهای قدیمی، شواهد VPS مالک و مجوز Normal همچنان بازند. Normal غیرفعال؛ پذیرش تولیدی صادر نشده.
- [گزارش مستقل انگلیسی](project/evidence/execution/ARB-EXEC-CORR-REVIEW-001.md). هیچ مرحلهٔ بعدی آغاز نشده است.


### 2026-12-08 — CP-ARB-EXEC-ACCEPT-001
- تصمیم ۸۷ A مالک: پذیرش مشروط آفلاین مرحله هشتم و اصلاحیه ARB-EXEC-CORR-001. [ثبت پذیرش](project/evidence/execution/ARB-EXEC-ACCEPT-001.md).
- ۱۵۳ تست موفق طبق گزارش Codex؛ بازاجرای مستقل انجام نشده. تمامی تصمیمات ۱–۸۷، محدودیت‌ها و شواهد باز عملیاتی محفوظ هستند.
- وضعیت: CONDITIONALLY ACCEPTED OFFLINE — NORMAL DISABLED — STOP. هیچ مرحله بعدی آزاد یا آغاز نشده است.


### 2026-12-08 — FINAL-INTEGRATION-001 — اصلاحات محلی و نتیجهٔ یکپارچه‌سازی

- استخر METIS/m.USDT از کد رسمی Router محاسبه شد. مشاهدهٔ عمومی Metis بدون فایل هش پشتیبانی می‌شود و مسیر اجرای محافظت‌شده همچنان شواهد مستقل می‌خواهد. تخمین Metis، تفکیک L1 و L2 را با قواعد بلوک Shanghai اعمال می‌کند.
- SaucerSwap در صورت نیاز alias استخر را از Mirror Node با Factory تطبیق می‌دهد و وضعیت ارتباط USDC حساب را مشاهده می‌کند. KuCoin در حالت General فقط‌خواندنی نرخ taker حساب را می‌خواند. سود تخمینی، مبلغ جزئی و کفایت موجودی در گزارش جدا دیده می‌شوند.
- نمونهٔ تنظیمات هر دو Worker و دستور یکپارچه در README آمده‌اند. ۱۵۳ آزمون مبنا به علاوهٔ هفت آزمون جدید، مجموعاً ۱۶۰ آزمون، با منع ساخت socket موفق شدند. هیچ تست عملی یا عملیات معاملاتی واقعی اجرا نشد.
- تکمیل نهایی باز است. شواهد مستقل استقرار، هزینهٔ کامل بومی و HTS، کران عملی هزینهٔ Metis، تأیید حساب و ارائه‌دهندگان تطبیق و تسویهٔ واقعی همچنان لازم‌اند. Normal غیرفعال است. [گزارش دامنه، منابع و آزمون‌ها](project/evidence/FINAL-INTEGRATION-001.md)


### 2026-12-08 — FINAL-INTEGRATION-001 — ادامه و انتشار

- نسخهٔ `cf025b06385bd921efb91b4e9fa7eac08be6f571` پس از بازاجرای ۱۶۰ آزمون منتشر شد. ادامهٔ کار مقایسهٔ خودکار هش‌های SaucerSwap از Mirror Node، تخمین HAPI برای Association/Approval، سود تخمینی HBAR تحت پوشش کافی، و دریافت رکورد ریشهٔ Hedera و رسید finalized متیس را اضافه کرد.
- تخمین Metis مبلغ عملیات قابل‌برآورد را در محاسبهٔ ناقص حفظ می‌کند. مشاهدهٔ KuCoin برای fills شناسهٔ مثبت یکتا و cursor پیش‌رونده می‌خواهد. نبود فیلد اختیاری مالیات فقط با سیاست مستقل تأییدشدهٔ بدون مالیات قابل تفسیر است.
- ۱۶۵ آزمون با منع ساخت socket موفق شدند. بررسی RPC، REST، WebSocket، VPS یا عملیات معاملاتی واقعی انجام نشد. Normal غیرفعال است.
- مقایسهٔ هش زمان اجرا با بازبینی مستقل ABI مستقر و بررسی proxy یکسان نیست. کران اجرایی هزینهٔ L1 متیس، هزینهٔ دقیق swap بومی Hedera، و تطبیق گردش دارایی و تسویهٔ واقعی میان ارائه‌دهندگان بازند. [شواهد و حدود](project/evidence/FINAL-INTEGRATION-001.md)


### 2026-12-08 — FINAL-INTEGRATION-001 — اصلاح رخداد گزارش‌شدهٔ VPS

- مبنا `1529843b0300a7d6e43948043a1ebda50df8f3af` است. طبق گزارش مالک، دو Worker و REST/WS کوکوین شروع شدند، Hedera در `eth_chainId` شکست خورد، Metis پس از اتصال در موجودی تأخیر داشت و هیچ چرخهٔ کامل و توقف پاک مشاهده نشد.
- کد مرجع Zilliqa از Web3 با timeout ثابت و کلاینت KuCoin در این مخزن از اتصال IPv4 محلی با TLS استفاده می‌کند. الگوی IPv4 به خواندن RPC هر شبکه و Mirror جداگانه اعمال شد. HTTP، DNS، TLS، timeout و کد JSON-RPC به شکل پالایش‌شده گزارش می‌شوند. [RPC Manager مرجع](https://github.com/elvito2808/arbitragebot/blob/HEAD/rpc_manager.py)
- بودجهٔ جمعی برای خواندن‌های Simulation، توقف قابل لغو انتظار برای DNS/HTTP، و batch با کنترل هویت پاسخ و بازگشت به خواندن تکی پس از رد صریح پیاده شدند. بررسی RPC Hedera پیش از Mirror و زمان خواندن اطلاعات HTS محدود است. کنترل freshness و تطبیق بلوک حفظ شد. ابزارهای مالک مسیر جداگانهٔ `--rpc-only` دارند و ابزار Metis پیشرفت مراحل را گزارش می‌کند.
- ۱۷۰ آزمون با منع ساخت socket و socketpair موفق شدند. بررسی عملی VPS به اجرای فقط‌خواندنی مالک وابسته است. Normal غیرفعال است.


### 2026-12-08 — FINAL-INTEGRATION-001 — انتقال RPC به Web3.HTTPProvider

- به درخواست مالک، JSON-RPC هر دو شبکه از `Web3.HTTPProvider` استفاده می‌کند. مسیر قبلی HTTP برای JSON-RPC حذف شد. Mirror Node همچنان یک سرویس REST جداگانه است.
- مهلت‌ها، خواندن گروهی و تطبیق شناسهٔ پاسخ، IPv4 اختیاری، کنترل عملیات فقط‌خواندنی و لغو انتظار هنگام توقف حفظ شدند. Normal غیرفعال است.
- تمام ۱۷۲ آزمون با منع ساخت socket و socketpair موفق شدند. بررسی شناسهٔ هر دو شبکه، لغو انتظار، و جلوگیری از redirect با پاسخ‌های مصنوعی از مسیر Provider انجام شد. اتصال سرویس‌های انتخابی روی VPS نیازمند آزمون فقط‌خواندنی مالک است.


### 2026-12-08 — تفکیک مهلت اتصال از اعتبار قیمت

- به درخواست مالک، مهلت تعیین‌شده توسط ربات برای `eth_chainId` حذف شد. توقف دستی همچنان در زمان انتظار ممکن است. انتظار برای شناسهٔ زنجیره از زمان اعتبار قیمت کسر نمی‌شود. اعتبار قیمت پنج ثانیه و محدودیت درخواست‌های دیگر برقرارند. هر ۱۷۲ آزمون آفلاین با منع ساخت سوکت موفق شدند.


### 2026-12-08 — ردیابی تأخیر RPC

- گزینهٔ `--trace-rpc` روی هر دو ابزار تشخیص، زمان DNS، TCP، TLS/تونل پراکسی، انتظار سرآیند HTTP، خواندن بدنه و رمزگشایی JSON را بدون درج URL یا محتوای پاسخ ثبت می‌کند. زمان اتصال و پردازش سمت سرور باید با اجرای فقط‌خواندنی مالک مشاهده شود.
- هر ۱۷۴ آزمون آفلاین با منع ساخت سوکت موفق شدند. انتقال WebSocket در کد ربات فعال نشد.


### 2026-12-09 — حذف Mirror Node و انتقال RPC به config

- آدرس‌های EVM تأییدشده توسط مالک برای SaucerSwap اعمال شدند. پاسخ Factory همچنان باید با استخر ثابت تطبیق داشته باشد. شناسه‌های عددی همین قراردادها برای سازگاری مدارک استقرار و زیرساخت غیرفعال HAPI حفظ شدند.
- تماس‌های Mirror Node از Worker و ابزارهای تشخیص حذف شدند. Association، برنامهٔ سفارشی HTS و کارمزد کامل HAPI بدون مشاهدهٔ معتبر نامعلوم باقی می‌مانند. تخمین در دسترس گس Relay همچنان برای HBAR گزارش می‌شود.
- RPCها از `config.py` و در صورت وجود `rpc.local.toml` محلی خوانده می‌شوند. IPv4 برای هر دو RPC و REST/WS کوکوین پیش‌فرض است. Normal غیرفعال است.
- ۱۷۱ آزمون آفلاین با منع ساخت سوکت موفق شدند.


### 2026-12-09 — خواندن Association و کارمزد HTS از RPC

- به درخواست مالک، `isAssociated()` روی توکن USDC با `from` برابر کیف پول و `getTokenCustomFees(address)` برای USDC و WHBAR روی سرویس HTS `0x167` از طریق `eth_call` خوانده می‌شوند. پاسخ کوتاه، نامعتبر یا کد HTS غیر از SUCCESS به معنی «نامعلوم» است.
- Worker HBAR و ابزار تشخیص نتیجه را گزارش می‌کنند. خواندن قواعد به معنی محاسبهٔ هزینهٔ قطعی swap یا فعال‌شدن Normal نیست. Mirror Node دوباره افزوده نشد. ۱۷۳ آزمون با منع ساخت سوکت موفق شدند. قابلیت RPC انتخابی در VPS توسط مالک آزموده می‌شود.


### 2026-12-09 — آزمون ۲۴ساعتهٔ فقط‌خواندنی

- اجرای ۲۴ساعته با حجم ۱۰۰۰ HBAR و تنظیم مستقل METIS فراهم شد. ثبت هر جهت، کفایت موجودی، خطا، علت راه‌اندازی مجدد و جمع سود تخمینی بر اساس قیمت و هزینهٔ در دسترس انجام می‌شود. نامزدهای با هزینهٔ ناقص در جمع سود قرار نمی‌گیرند.
- بازاجرای ربات پس از خطای کشنده، مهلت اولیه را تمدید نمی‌کند. ۱۷۷ آزمون با منع ساخت سوکت موفق شدند. اجرای ۲۴ساعتهٔ عملی روی VPS مالک باقی است و Normal غیرفعال است.


### 2026-12-09 — پیگیری خروجی Metis در آزمون ۲۴ساعته

- گزارش جاری ۷۸ نتیجهٔ نامعلوم از ۸۲ ارزیابی جهت METIS نشان داد. در Simulation عمومی، ساخت محلی دو سمت دیگر به درخواست تکراری بررسی بلوک نیاز ندارد. اعتبار نهایی هر دو سمت و تنظیم پنج‌ثانیه حفظ شدند.
- وقتی موجودی قطعی برای عملیات کافی نیست، برآورد گس RPC انجام نمی‌شود و هزینه به‌عنوان نامعلوم گزارش می‌شود. لاگ انقضا، تغییر هش بلوک و خطای حمل‌ونقل را جدا می‌کند.
- ۱۷۹ آزمون آفلاین با منع ساخت سوکت موفق شدند. اثر عملی اصلاح روی VPS هنوز تأیید نشده است.


### 2026-12-09 — دفتر چندروزهٔ Dry-Run

- موجودی فرضی از فایل تنظیمات مالک خوانده می‌شود و هر معاملهٔ دوطرفه همراه با تغییر اتمی موجودی، منبع قیمت، کارمزد برآوردی و سود در SQLite ثبت می‌شود. گزارش روزانهٔ UTC مسیر ارزیابی قیمت و دفتر معاملات فرضی را جدا نگه می‌دارد. راه‌اندازی مجدد فرایند دفتر را بازنشانی نمی‌کند.
- برآورد هزینه از RPC یا نمونهٔ رسید موفق همان مسیر می‌آید. برآورد نامعلوم به صفر تبدیل نمی‌شود. پشتیبانی RPCهای VPS از خواندن رسیدهای نمونه باید در اجرای مالک بررسی شود. هیچ امضا، سفارش یا تراکنش واقعی ارسال نمی‌شود.
- ۱۸۱ آزمون با منع ساخت سوکت موفق شدند.

### METIS-PRODUCTION-001 — offline service checkpoint

The protected-PR delivery adds a METIS-only Dry-Run service, CLI, fee-aware paper accounting, independent balance polling and proposed Ubuntu unit. Baseline 181 tests and implementation 191 tests passed under socket denial. Real Normal, VPS verification, enforceable Metis L1 fee bounds and complete account settlement remain on hold. [Decision evidence and owner procedure](project/evidence/METIS-PRODUCTION-001.md)

METIS-PRODUCTION-CORR-001 corrected the NetSwap fee diagnostic after Agent 0 found a successful-plan logging failure. Codex reproduced it on BUY and SELL and passed all 192 socket-denied tests after correction. Independent acceptance and production verification remain pending. [Correction evidence](project/evidence/METIS-PRODUCTION-001.md#metis-production-corr-001--netswap-bounded-fee-diagnostics)

### METIS-DUAL-PAIR-CORR-001

One service worker now evaluates METIS/m.USDT and METIS/m.USDC using exact configured volumes and shared KuCoin depth. Offline verification passed 202 tests. Owner VPS verification, independent acceptance, merge and Normal activation remain on hold. [Disposition matrix, contract sources, test results and migration procedure](project/evidence/METIS-DUAL-PAIR-CORR-001.md)

### 2026-12-18 — DEX-POLYGON-QUICKSWAP-V2-CORR-002

- **تصمیم مالک** طبق [بازبینی PR #20](https://github.com/elvito2808/Bot-Arbitrage/pull/20#pullrequestreview-6419523897) فقط دریافت قیمت خرید و فروش ۱۰٬۰۰۰ ORBS از استخر تعیین‌شده در Polygon QuickSwap V2 مجاز است. شاخهٔ `feature/polygon-quickswap-v2` از `1f43d479471d5d00052c5309f0418582ee56df3c` شروع شد.
- **تغییرات** در `dex/quickswap/client.py` و چهار فایل مستقل `dex/quickswap/abi/{erc20,factory,pair,router}.json` از الگوی Web3 در NetSwap استفاده شد. ابزار `tools/check_quickswap.py` اتصال، روابط قراردادها، ذخایر، هزینهٔ خرید و دریافتی فروش را به USDC.e نمایش می‌دهد. محاسبات مستقیم باید با هر دو پاسخ Router در همان بلوک برابر باشند. کارمزد استخر لحاظ شده و گس POL جداست.
- **منابع** رابط‌های رسمی QuickSwap Core و Periphery در ۲۰۲۶-۱۲-۱۸ با solc 0.6.12 استخراج شدند. پیوند نسخه‌های دقیق، آدرس‌ها و روش اجرا در [گزارش مأموریت](project/evidence/quickswap/DEX-POLYGON-QUICKSWAP-V2-001.md) ثبت شده‌اند.
- **تست آفلاین** با `python -B tools/run_offline_tests.py` و مسدود بودن سوکت‌ها، ۳۱۱ تست پایه و ۳۱۳ تست نهایی گذشت. در `tests/test_quickswap.py` پاسخ‌های شبیه‌سازی‌شده و توقف نمایش قیمت هنگام خطا بررسی شدند.
- **وضعیت و گام بعد** مالک از ریشهٔ مخزن `python3 -m tools.check_quickswap` را روی VPS اجرا کند. تست زنده انجام نشده است. تطبیق کد و ABI مستقر، پراکسی و رفتار انتقال توکن‌ها (R02) و احراز رویداد Swap در رسید (R01) همچنان باز هستند. [PR #20](https://github.com/elvito2808/Bot-Arbitrage/pull/20) در حالت Draft باقی می‌ماند.
