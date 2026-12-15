# Bot-Arbitrage — نسخه نهایی

**FINAL-OWNER-ACCEPT-001 — 2026-12-15**

نسخه اجرایی پذیرفته‌شده مالک: `86db6258262cb2e945e87b22443304817f1d754c`. [PR #13](https://github.com/elvito2808/Bot-Arbitrage/pull/13) در main ادغام شد. توسعه محدوده فعلی METIS پایان یافت. Normal غیرفعال است؛ HBAR در سرویس فعلی فعال نیست.

## راهنمای نسخه نهایی METIS

- هر دو جهت NetSwap METIS/m.USDT و METIS/m.USDC در برابر KuCoin METIS/USDT؛ حجم پیش‌فرض 50، آستانه 0.15 USDT، چرخه و retry پنج ثانیه، اعتبار قیمت ده ثانیه، تازه‌سازی موجودی 1800 ثانیه.
- مدل هزینه مصوب: KuCoin 0.1% در USDT، NetSwap/Metis مجموع 0.3% شامل هزینه استخر؛ استیبل‌کوین 1:1. سود Dry-Run فرضی است. هر سمت اجرای واقعی فقط یک تلاش دارد؛ Normal مجوز جداگانه مالک می‌خواهد.
- تنظیمات در /etc/metis-bot/service.json و balances.json؛ اطلاعات اتصال فقط محلی در readonly.env. [نمونه تنظیمات](examples/metis-service.json)، [موجودی فرضی](examples/paper-balances.json)، [نصب و قفل مشترک VPS](project/evidence/METIS-VPS-CORR-001.md).

```sh
cd /opt/metis-bot
.venv/bin/python -m metis_cli
systemctl status metis-bot.service --no-pager -l
systemctl start metis-bot.service
systemctl stop metis-bot.service
systemctl restart metis-bot.service
journalctl -u metis-bot.service -f -o cat
```

منوی اصلی 5 برای METIS؛ زیرمنو 5 تنظیمات، 6 حالت، 7 کنسول، 8 معاملات، 9 خطاها، 10 سود، 0 بازگشت. لاگ‌ها در /var/lib/metis-bot/logs/METIS/ شامل arbitrage_bot.log، trades.log و errors.log هستند. تاریخچه SQLite حفظ می‌شود و موجودی فرضی در Session جدید از تنظیمات اولیه بارگذاری می‌شود.

قالب INFO: شروع چرخه، قیمت واحد سه بازار، چهار مسیر با هزینه خرید و دریافتی خالص فروش، سود و نتیجه. Eligible opportunity به تنهایی اثبات ثبت معامله نیست؛ filled_dry_run ثبت فرضی و already_recorded جلوگیری از تکرار است. [شواهد قالب](project/evidence/METIS-LOG-FORMAT-001.md).

230 آزمون آفلاین طبق گزارش Codex؛ مالک اجرای VPS و قالب نهایی را در 15 دسامبر تأیید کرد. گزارش کنترلر پیش از ارتقا 39.590406 USDT سود فرضی بود. معاملات واقعی آزموده نشده‌اند. [تصمیم مصوب هزینه و اجرا](project/evidence/METIS-OWNER-SIMPLIFY-001.md) و [نقشه راه](ROADMAP.md).

## مستندات تاریخی

بخش‌های زیر مربوط به مسیرهای قدیمی Simulation هستند؛ در تعارض، راهنمای نسخه نهایی بالا برای سرویس METIS مقدم است.

## نصب و اجرای همزمان Simulation

روی Linux به Python 3.12، ماژول `venv` و برای آزمون آفلاین به
`libseccomp.so.2` (بستهٔ `libseccomp2` در Debian/Ubuntu) نیاز دارید.
در ریشهٔ مخزن اجرا کنید.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp -n .env.example .env
cp -n examples/hbar.json hbar.json
cp -n examples/metis.json metis.json
```

در `.env`، نشانی عمومی EVM کیف‌ها را در `HEDERA_ACCOUNT_ADDRESS` و
`METIS_ACCOUNT_ADDRESS` قرار دهید. جریان عمومی KuCoin بدون کلید اجرا می‌شود.
با `--kucoin-balances` و کلید General فقط‌خواندنی، موجودی و نرخ taker حساب
خوانده می‌شوند. Hedera، Metis و KuCoin از IPv4 استفاده می‌کنند.
نشانی‌های عمومی پیش‌فرض RPC در `config.py` هستند. برای حفظ نشانی‌های انتخابی
سرور، در ریشهٔ مخزن فایل محلی `rpc.local.toml` بسازید. این فایل در Git ثبت
نمی‌شود.

```toml
[rpc]
hedera = "https://mainnet.hashio.io/api"
metis = "https://andromeda.metis.io/?owner=1088"
```

در صورت استفاده از RPC اختصاصی، مقادیر نمونه را با نشانی‌های فعلی خود جایگزین
کنید. نشانی‌های RPC، گزینه‌های IPv4 و آدرس alias استخر از `.env` خوانده
نمی‌شوند.
برای اجرای فقط‌خواندنی روی VPS مالک از دستور زیر استفاده کنید.

```sh
.venv/bin/python -m main_bot --integrated --settings hbar.json --metis-settings metis.json
```

برای بارگذاری دستی فایل‌های Worker، `kill -HUP <pid>` بفرستید. تنظیمات اتصال
و حساب هنگام راه‌اندازی خوانده می‌شوند. لاگ‌های هر Worker در پوشهٔ جداگانهٔ
`logs/HBAR/` و `logs/METIS/` قرار دارند. حالت عمومی فقط Simulation است.

## آزمون ۲۴ساعتهٔ Simulation

این آزمون HBAR را با حجم ۱۰۰۰ و METIS را با حجم پیش‌فرض ۵۰ و آستانهٔ هر Worker
اجرا می‌کند. می‌توانید فایل تنظیمات متیس خود را با `--metis-settings metis.json`
بدهید. قیمت و عمق بازار از RPC و KuCoin واقعی خوانده می‌شوند. هر فرصت با
برآورد معتبر بالای آستانه، به شکل بازپخش فرضی دو سمت با همان قیمت‌ها ثبت
می‌شود. وضعیت کفایت موجودی جدا ثبت می‌شود. فرصت‌های تکراری در چرخه‌های
مختلف جداگانه شمارش می‌شوند. نتیجهٔ ناقص تنها به‌عنوان نامزد ثبت می‌شود و
در جمع سود تخمینی وارد نمی‌شود. جمع برآوردها بازده یک کیف‌پول یا سود
تحقق‌یافته محسوب نمی‌شود. برای این گزارش نیازی به موجودی فرضی نیست.
Normal و ارسال یا امضای تراکنش در این مسیر فعال نمی‌شوند.

در ریشهٔ مخزن روی VPS دارای systemd:

```sh
run_dir="$PWD/simulation-runs/$(date -u +%Y%m%dT%H%M%SZ)"
systemd-run --unit="arb-sim-$(basename "$run_dir")"   --working-directory="$PWD" --property=TimeoutStopSec=30s   "$PWD/.venv/bin/python" -m tools.simulation_24h --directory "$run_dir"
printf '%s\n' "$run_dir"
```

سرویس پس از قطع SSH ادامه دارد. خطاهای گذرا در چرخهٔ بعد دوباره بررسی می‌شوند.
در صورت خروج Worker به‌علت خطای غیرمنتظره، اجراکننده پس از مکث فرایند ربات را
دوباره شروع می‌کند و مهلت اصلی ۲۴ساعته از نو محاسبه نمی‌شود.

- `assessments.jsonl` قیمت‌ها، وضعیت هر جهت و تخمین‌های موجود
- `errors.jsonl` هشدارها، خطاها، علت راه‌اندازی مجددِ شناخته‌شده و کد خروج
- `process.log` خروجی فرایند و `lifecycle.jsonl` شناسهٔ هر اجرا
- `summary.json` شمارش فرصت‌ها و جمع سودهای تخمینی پس از پایان

برای مشاهدهٔ گزارش جاری:

```sh
.venv/bin/python -m tools.simulation_24h --directory "$run_dir" --report-only
```

## آزمون چندروزه با موجودی Dry-Run

نمونهٔ `examples/paper-balances.json` را به `paper-balances.json` کپی کنید
و موجودی مستقل هر محل را خودتان وارد کنید. مقادیر نمونه صفر هستند. اجرای
`tools.simulation_24h` با `--days 3 --paper-balances paper-balances.json`
سه روز بازار را با همان تنظیم‌های Worker پایش می‌کند. مقایسه از دادهٔ جاری
RPC و KuCoin استفاده می‌کند. فقط فرصتی که برآورد هزینه و سود موجود دارد
و موجودی فرضی برای هر دو سمت کافی است در دفتر Dry-Run ثبت می‌شود.
در هر چرخه، اولین جهت قابل اجرا به ترتیب سود تخمینی ثبت می‌شود. همان جفت
مشاهدهٔ بلوک و زمان KuCoin برای همان جهت دوباره شمارش نمی‌شود.

دفتر `paper.sqlite3` هر دو سمت، مبلغ کارمزد برآوردی و تغییر موجودی را
اتمی ثبت می‌کند و در راه‌اندازی مجدد فرایند باقی می‌ماند.
`--report-only` بخش `dry_run.daily_utc` را با تعداد و سود شبیه‌سازی‌شده
به تفکیک روز و Worker نشان می‌دهد. فرصت‌های با هزینهٔ مجهول فقط در ارزیابی
بازار ثبت می‌شوند. موجودی فرضی در شبکه وجود ندارد و نمی‌تواند نتیجهٔ
`eth_estimateGas` برای کیف‌پول واقعی را تغییر دهد. در آغاز هر اجرای جدید،
پوشه‌ای تازه بسازید تا موجودی اولیه از فایل خوانده شود.

در Dry-Run متیس، سود ثبت‌شده پس از هزینهٔ استخر و کارمزد برآوردی KuCoin
و پیش از هزینهٔ شبکهٔ متیس است. موجودی واقعی، Allowance و نمونه‌های گس
در ثبت معاملهٔ فرضی متیس دخالت ندارند. موجودی فرضی دو صرافی از دفتر
Dry-Run بررسی می‌شود.

برای HBAR، گزینهٔ `--paper-fee-samples paper-fees.json` می‌تواند رسیدهای
موفق همان Router، مسیر و جهت را از RPC بخواند. زیر کلید `HBAR` برای هر
جهت `buy` یا `sell` یک تا پنج هش واقعی تراکنش EVM قرار دهید.

## بررسی اتصال RPC روی VPS

ارتباط JSON-RPC هر دو شبکه از طریق `Web3.HTTPProvider` انجام می‌شود.
پس از دریافت نسخهٔ جدید، وابستگی‌های محیط موجود را با
`.venv/bin/python -m pip install -r requirements.txt` نصب کنید.
نشانی‌های RPC از تنظیمات بخش نصب خوانده می‌شوند.

از نسخهٔ جاری `main` و همان `.env`، ابتدا فقط شناسهٔ زنجیره را بررسی کنید.
این دو فرمان به نشانی کیف یا کلید API وابسته نیستند.
برای بررسی شناسهٔ زنجیره، ربات مهلت انتظار تعیین نمی‌کند. اگر پاسخی نیامد،
با Ctrl-C بررسی را متوقف کنید. اعتبار قیمت همچنان پنج ثانیه است.

```sh
.venv/bin/python -m tools.check_saucerswap --rpc-only
.venv/bin/python -m tools.check_netswap --rpc-only
```

برای تشخیص تأخیر، با `--trace-rpc` زمان مراحل را در کنسول و لاگ Worker ببینید.

```sh
.venv/bin/python -m tools.check_saucerswap --rpc-only --trace-rpc
.venv/bin/python -m tools.check_netswap --rpc-only --trace-rpc
```

ردیابی نام مرحله و زمان را گزارش می‌کند. در صورت استفاده از پراکسی HTTPS،
زمان ایجاد تونل و TLS از زمان درخواست و انتظار سرآیند جدا می‌شود. در اتصال
بازیافتی ممکن است DNS و TCP دوباره لازم نباشند.

با موفقیت بررسی شناسه، ابزارهای بالا را بدون `--rpc-only` و سپس هر دو Worker
را با فرمان یکپارچه اجرا کنید. ابزار Metis پیش از خواندن موجودی/Allowance و
پیش از هر تخمین مرحله را اعلام می‌کند. اگر مرحله‌ای به مهلت برسد، دستهٔ خطا
در لاگ می‌آید. درخواست‌های گروهی با حفظ بلوک ثابت و شناسهٔ هر پاسخ استفاده
می‌شوند. در صورت رد صریح batch توسط RPC، همان خواندن‌ها در بودجهٔ باقی‌مانده
تکی انجام می‌شوند. اعتبار قیمت تمدید نمی‌شود.

با Ctrl-C یا SIGTERM توقف را بررسی کنید. در گزارش فقط‌خواندنی مالک، SHA،
نتیجهٔ بررسی شناسه و IPv4، نخستین مرحلهٔ خطادار، نخستین خروجی هر جهت و وضعیت
توقف مفید است. URL خصوصی، توکن و اطلاعات احراز هویت را حذف کنید.

## تست داخلی آفلاین

روی Linux با Python 3.12 و کتابخانهٔ `libseccomp.so.2`، از ریشهٔ مخزن اجرا کنید.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m tools.run_offline_tests
```

## بررسی فقط‌خواندنی روی VPS مالک

آدرس عمومی EVM کیف پول را در `.env` و در صورت نیاز نشانی RPC را در
`rpc.local.toml` تنظیم کنید. سپس دستور زیر را روی VPS اجرا کنید.

```sh
.venv/bin/python -m tools.check_saucerswap --debug
```

این ابزار قیمت خرید و فروش دقیق حجم HBAR، موجودی، ذخایر استخر و تخمین گس
Relay را گزارش می‌کند. خروجی در `logs/HBAR/` ذخیره می‌شود. هیچ کلید خصوصی
برای این بررسی لازم نیست. کلاینت نشانی ثابت EVM استخر را مستقیماً با پاسخ
Factory مقایسه می‌کند.

## Worker در حالت Simulation

```sh
.venv/bin/python -m main_bot --settings hbar.json
```

فایل تنظیمات اختیاری است. نمونهٔ `hbar.json`:

```json
{"amount":"10000","profit_threshold":"0.15","interval":10,"enabled":true,"log_level":"INFO","mode":"Simulation"}
```

برای اعمال دستی تنظیمات، پس از ذخیرهٔ فایل دستور `kill -HUP <worker-pid>`
را اجرا کنید. تنظیم نامعتبر رد می‌شود و تنظیم قبلی حفظ می‌شود. برای تغییر RPC،
آدرس، قرارداد یا کلید باید فرایند دوباره راه‌اندازی شود. این فرمان Worker
فقط‌خواندنی را اجرا می‌کند و قیمت و موجودی را گزارش می‌دهد. مقایسه سود هر دو
جهت به دادهٔ بازار مقابل و پوشش کامل هزینه نیاز دارد.

برای بررسی مستقل ABI و هش بایت‌کد مستقر، انواع کلید عمومی، Association و
هزینه‌های HTS، مراحل گزارش [SAUCERSWAP-CORR-001](project/evidence/saucerswap/SAUCERSWAP-CORR-001.md)
را دنبال کنید. برای ابزار تشخیص هیچ کلید خصوصی لازم نیست.

## Worker متیس و بررسی NetSwap

استخر METIS/m.USDT از پارامترهای رسمی Router و Factory با CREATE2 به دست
می‌آید. در Simulation، کلاینت وجود کد، هویت و ترتیب توکن‌ها، decimals و تطابق
قیمت Router با محاسبهٔ ذخایر را در یک بلوک بررسی می‌کند. هش‌های مستقل بایت‌کد
برای اجرای محافظت‌شده ضروری‌اند. اگر چنین فایل بررسی‌شده‌ای دارید، می‌توانید
با `METIS_DEPLOYMENT_FILE` آن را برای Simulation نیز اعمال کنید.

```sh
.venv/bin/python -m tools.check_netswap
.venv/bin/python -m main_bot --integrated-metis --metis-settings metis.json
```

تخمین Metis پیش از Shanghai از گس شامل L1 استفاده می‌کند. از Shanghai، تخمین
L1 از GasPriceOracle به تخمین L2 اضافه می‌شود. هر دو مسیر تخمینی هستند و
تحمیل سقف هزینه نیاز به شواهد جدا دارد. اگر nonce پایدار یا برآورد عملیات
پیش‌نیاز در دسترس نباشد، محاسبه ناقص گزارش می‌شود.

## KuCoin Classic Spot

بررسی عملی فقط پس از تکمیل همه مراحل و توسط مالک روی VPS انجام می‌شود.
`tools.check_kucoin` یک بررسی فقط‌خواندنی عمق بازار برای HBAR-USDT و METIS-USDT
انجام می‌دهد. اجرای آن بدون کلید امکان‌پذیر است. برای موجودی، فقط کلید با
مجوز General/خواندن را به صورت محلی در `.env` قرار دهید.

```sh
.venv/bin/python -m tools.check_kucoin
.venv/bin/python -m tools.check_kucoin --balances
.venv/bin/python -m kucoin --hbar-settings hbar.json --metis-settings metis.json
```

فرمان سوم جریان عمومی Level 50 با REST fallback و چرخهٔ مستقل هر نماد را در
Simulation اجرا می‌کند. فایل‌های JSON اختیاری‌اند و مقادیر `amount`، `interval`،
`enabled`، `log_level` و `mode: "Simulation"` با `kill -HUP <pid>` اعمال
می‌شوند. گزارش‌ها در `logs/HBAR/` و `logs/METIS/` هستند.

برآورد ۰٫۱٪ با ارز کسر کارمزد فرضی در ابزار مشاهده به‌وضوح علامت‌گذاری می‌شود.
تأیید نوع حساب، ارز و نحوهٔ گرد کردن کارمزد و وضعیت بازار روی VPS باقی است.
هیچ فرمان Normal یا ارسال سفارش وجود ندارد.
[گزارش تحویل KuCoin](project/evidence/kucoin/KUCOIN-IMPL-001.md)

## HBAR یکپارچه در حالت Simulation

پس از پایان تمام مراحل توسعه، مالک می‌تواند روی VPS از ریشهٔ مخزن Worker
فقط‌خواندنی SaucerSwap و KuCoin را راه‌اندازی کند. ابتدا وابستگی‌ها و تست آفلاین
را طبق بخش بالا اجرا کند. `HEDERA_ACCOUNT_ADDRESS` را در `.env` تنظیم کند.
آدرس تعیین‌شدهٔ استخر بدون تماس با Mirror Node با پاسخ Factory تطبیق داده می‌شود.
حالت عمومی KuCoin کلید نمی‌خواهد. برای مشاهدهٔ موجودی KuCoin، از کلید مجاز
General فقط‌خواندنی و گزینهٔ `--kucoin-balances` استفاده شود.

```sh
.venv/bin/python -m main_bot --integrated-hbar --settings hbar.json
```

فایل نمونهٔ `hbar.json`:

```json
{"amount":"10000","profit_threshold":"0.15","interval":10,"enabled":true,"log_level":"INFO","mode":"Simulation"}
```

با `kill -HUP <pid>` تغییرات معتبر در مرز چرخه برای هر دو سمت اعمال می‌شوند.
RPC، والت و کلیدها نیاز به راه‌اندازی مجدد دارند. با Ctrl-C یا
`kill -TERM <pid>` جریان عمومی و Worker متوقف می‌شوند. لاگ INFO/DEBUG در
`logs/HBAR/arbitrage_bot.log` است. `errors.log` برای خطاها و `trades.log`
برای اجرای تجاری است و Simulation در فایل معاملات چیزی ثبت نمی‌کند.

در مسیر عمومی HBAR، در صورت دسترسی، گس Relay به عنوان تخمین swap گزارش
می‌شود. ربات هنگام تازه‌سازی موجودی، Association کیف پول با USDC و قواعد
کارمزد سفارشی USDC و WHBAR را مستقیماً از RPC می‌خواند. ابزار SaucerSwap
هم این موارد را در خروجی نشان می‌دهد. خطای خواندن به وضعیت نامعلوم منجر
می‌شود. دریافت قواعد کارمزد، هزینهٔ کامل swap یا پیش‌نیازها را تعیین نمی‌کند.
`partial_subtotal` فقط اجزای در دسترس را منعکس می‌کند.
کفایت موجودی جداگانه گزارش می‌شود. هیچ کلید والت،
امضا یا سفارش در این مسیر استفاده نمی‌شود. بررسی عملی و ارسال خروجی بدون
اطلاعات محرمانه فقط پس از تمام مراحل بر عهدهٔ مالک است.
[گزارش مرحلهٔ ۶](project/evidence/arbitrage/ARB-SIM-IMPL-001.md)

## مرحلهٔ ۷ — اجرای همزمان HBAR و METIS در Simulation

تنظیمات و دستور اجرای همزمان در ابتدای راهنما آمده‌اند. فایل‌های JSON مستقل‌اند
و نمونهٔ هر دو Worker در پوشهٔ `examples/` است.

گزینهٔ `--integrated-hbar` و فرمان‌های مستقل قبلی همچنان در دسترس‌اند.
در اجرای همزمان، هر Worker چرخهٔ مستقل و هر نماد عمق و اعتبار جداگانه دارد.
یک کلاینت و جریان عمومی KuCoin مشترک است. در صورت افزودن
`--kucoin-balances`، یک snapshot از موجودی قابل‌مصرف حساب، بدون مقادیر held،
در شروع و سپس هر ۳۰۰ ثانیه برای هر دو Worker استفاده می‌شود. هر Worker
کفایت موجودی را مستقل گزارش می‌کند و Simulation رزرو انجام نمی‌دهد. هنگام
قطعی یا انقضای موجودی، وضعیت تأمین موجودی نامعلوم است.

پس از تغییر یک یا هر دو فایل، یک `kill -HUP <pid>` بفرستید. هر Worker تغییر
معتبر را در مرز چرخهٔ خودش اعمال می‌کند و در صورت تنظیم نامعتبر، تنظیمات قبلی
را حفظ می‌کند. تنظیمات اتصال، استقرار و حساب نیاز به restart دارند. با
Ctrl-C یا `kill -TERM <pid>` Workerها و جریان مشترک متوقف می‌شوند. مهلت
پیوستن Threadها ۱۵ ثانیه است و عبور از مهلت با خطا گزارش می‌شود. لاگ‌های
`logs/HBAR/` و `logs/METIS/` مستقل‌اند و Simulation در `trades.log` معامله ثبت
نمی‌کند. `estimated_profit` سود فرضی پس از هزینه‌های تخمینی است و
`estimate_above_threshold` مقایسهٔ همین رقم با آستانهٔ Worker. با نبود شواهد
برای کران معتبر، `bounded_profit` خالی است. وقتی هزینه‌ای قابل تخمین نباشد،
`partial_subtotal` فقط جمع اجزای موجود را نشان می‌دهد. سود تحقق‌یافته برای
Simulation وجود ندارد. `independent_funding` جدا از سود گزارش می‌شود.

رزرو آزمایشی فقط در حافظهٔ یک فرایند است. شروع مجدد نیازمند شواهد معتبر و
تعیین تکلیف journalهای قبلی برای هر پذیرش اجرایی آینده است. ثبت پیوند بین دو بازار و بازیابی محافظه‌کارانه در مرحلهٔ ۸ اضافه شده است؛
وضعیت شواهد و حدود پذیرش در بخش بعد آمده‌اند.
Normal غیرفعال است. [شواهد تحویل مرحلهٔ ۷](project/evidence/coordination/WORKER-COORD-IMPL-001.md)

## مرحلهٔ ۸ — هماهنگی اجرا و بازیابی آفلاین

فرمان عمومی همچنان Simulation را اجرا می‌کند. `mode: "Normal"` در فایل JSON
به‌تنهایی پذیرفته نمی‌شود. مسیر اجرایی فقط با ارائه‌دهندگان تزریقی و داده‌های
مصنوعی آزموده شده است. فعال‌سازی آینده به پذیرش مستقل مرحله، نتایج آزمون
آفلاین، شواهد فقط‌خواندنی VPS مالک، تأیید مستقل استقرار و هزینه‌ها،
تعیین تکلیف journalها و مجوز صریح و جداگانهٔ مالک نیاز دارد.

برای هر Worker، `"max_loss":"0.15"` سقف زیان محاسبه‌شدهٔ تکمیل و
`"second_leg_retries":3` حداکثر تکرار پس از تلاش اول است. مقدار تعداد
تلاش مجدد می‌تواند از صفر تا سه باشد. ورود اولیه همچنان به سود کران‌دار
بیشتر از ۰٫۱۵ نیاز دارد. در هر چهار جهت DEX اول است. تکمیل FOK پس از نتیجهٔ
قطعی و محاسبهٔ مقدار باقیمانده بررسی می‌شود. هزینه‌های قبلی در محاسبهٔ
سقف زیان لحاظ می‌شوند و سقف، تضمین زیان تحقق‌یافته نیست.

با SIGHUP پذیرش معاملهٔ جدید در مرز تغییر تنظیمات متوقف می‌شود و تنظیمات
معاملهٔ جاری تا تعیین تکلیف ثابت می‌ماند. Ctrl-C یا SIGTERM پذیرش جدید را
می‌بندد. در فرصت زمانی توقف، نتیجهٔ عملیات موجود بررسی می‌شود و وضعیت
حل‌نشده برای بازیابی حفظ می‌گردد. مهلت ۳۰ ثانیه به معنای شکست نیست.
پس از راه‌اندازی مجدد فقط همان شناسهٔ ثبت‌شده بررسی می‌شود. معاملهٔ نیمه‌تمام
با سمت باز نیاز به تعیین تکلیف معتبر دارد. برای رفع وضعیت مسدود، فایل‌های
journal را پاک، جایگزین یا ویرایش نکنید. رزرو در حافظه است؛ پیوند و نتیجهٔ
معامله در journal موجود KuCoin ثبت می‌شود. قفل اجرای محلی برای نمونه‌های
همکار در میزبان و فضای نام فایل مشترک است. اثبات مالکیت میان چند میزبان
همچنان لازم است.

پس از پایان توسعه، مالک برای بررسی فقط‌خواندنی از فرمان‌های بخش مرحلهٔ ۷
استفاده کند. نشانی عمومی کیف‌پول‌ها و شواهد استقرار را جداگانه بررسی کند. لاگ‌های `logs/HBAR/` و `logs/METIS/` را برای عمق، تازگی قیمت،
موجودی قابل‌مصرف و وضعیت ناقص هزینه بررسی کند. در صورت نیاز به خواندن
موجودی KuCoin از کلید General فقط‌خواندنی استفاده کند. فقط خروجی پالایش‌شده،
بدون کلید، عبارت عبور و نشانی endpoint دارای دسترسی، برای بررسی ارسال شود.
[شواهد مرحلهٔ ۸](project/evidence/execution/ARB-EXEC-IMPL-001.md)

### مشاهدهٔ فقط‌خواندنی نتیجهٔ عملیات موجود

```sh
.venv/bin/python -m tools.check_netswap --transaction '<0x...>'
```

فرمان دریافت رسید Metis به پشتیبانی RPC از `finalized` و تطبیق هویت تراکنش و بلوک نیاز دارد و هزینهٔ
ثبت‌شدهٔ Metis را با قواعد Shanghai گزارش می‌کند. این رسیدها برای تطبیق
تسویه باید با گردش منتسب دارایی و وضعیت حساب تکمیل شوند.

### اصلاح آفلاین مرحلهٔ ۸ — تطبیق تسویه و حفاظت nonce

قبل از هر ارسال، مشاهدهٔ معتبر موجودی قابل‌مصرف و held با نشانگر منبع به
شناسهٔ معامله و عملیات پیوند می‌خورد. آزادسازی پس از تطبیق رسیدها و fills
با تغییرات منتسب به هر عملیات، تغییرات مستقل حساب و موجودی نهایی امکان‌پذیر
است. موجودی تازه به‌تنهایی کافی نیست. اگر شواهد ناقص یا متناقض باشد، منابع
مرتبط مسدود می‌مانند. رکوردهای قدیمی فاقد شواهد تسویه نیز نیاز به بررسی
معتبر دارند. journalها را برای رفع انسداد حذف یا ویرایش نکنید.

هزینهٔ واقعی در واحد دارایی و ارزش‌گذاری مستقل آن جدا ثبت می‌شوند. وجود
سقف معتبر هزینه می‌تواند برای محاسبهٔ کران سود و زیان استفاده شود، اما بدون
ارزش‌گذاری دقیق، سود تحقق‌یافتهٔ دقیق ثبت نمی‌شود. nonce متیس در journal
موجود بین مسیر یکپارچه و مسیر مستقل مشترک است. قفل همچنان محلی است و
انحصار حساب میان میزبان‌ها باید جداگانه ثابت شود.

Normal غیرفعال است. ارائه‌دهندگان واقعی شواهد تسویه و ارزش‌گذاری در فرمان
عمومی تنظیم نشده‌اند. بررسی VPS صرفاً خواندنی، توسط مالک و پس از پایان
توسعه باقی می‌ماند. [گزارش اصلاحیهٔ مرحلهٔ ۸](project/evidence/execution/ARB-EXEC-CORR-001.md)

[گزارش وضعیت FINAL-INTEGRATION-001](project/evidence/FINAL-INTEGRATION-001.md)

## METIS dual-pair Dry-Run service

The production-development Dry-Run entry point is `python -m metis_service`, under the existing metis-bot systemd unit. Use `python -m metis_cli` for local controls. The legacy Simulation commands use a separate pricing and reporting path. Use the service for dual-pair verification.

Copy the pair controls from [examples/metis-service.json](examples/metis-service.json). Top-level `enabled`, `amount` and `profit_threshold` control METIS/m.USDT. The same fields under `usdc` control METIS/m.USDC. An existing service file without `usdc` keeps its single-pair behavior. Menu 5 → 5 accepts fields such as `usdc.amount` and `usdc.enabled`. Set each starting paper balance independently under NetSwap in [examples/paper-balances.json](examples/paper-balances.json). Both routes share wallet METIS and the KuCoin Classic inventory.

The [current owner override and operating notes](project/evidence/METIS-OWNER-SIMPLIFY-001.md) supersede earlier METIS fee, verifier and retry instructions. Both pairs work without a deployment manifest. Dry-Run uses hypothetical balances and fixed cost assumptions of 0.1% KuCoin in USDT and 0.3% aggregate NetSwap/Metis including embedded pool fees. Menu 5 → 10 separates paper results from actual history. Normal requires separate owner authorization and stays inactive. Each leg has one submission attempt. One-sided execution leaves exposure and triggers a balance refresh.
