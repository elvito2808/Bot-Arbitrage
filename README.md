# Bot-Arbitrage

راهنمای پروژه و تصمیمات مالک در [نقشه راه](ROADMAP.md) ثبت شده‌اند.
ماژول SaucerSwap V1 شامل ابزار تشخیص فقط‌خواندنی و آزمون‌های داخلی است.
جزئیات منابع، آزمون‌ها، مراحل بررسی روی VPS و موارد باز در [گزارش تحویل](project/evidence/saucerswap/SAUCERSWAP-IMPL-001.md) آمده‌اند.

## تست داخلی آفلاین

روی Linux با Python 3.12 و کتابخانهٔ `libseccomp.so.2`، از ریشهٔ مخزن اجرا کنید.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m tools.run_offline_tests
```

## بررسی فقط‌خواندنی روی VPS مالک

`.env.example` را به `.env` کپی کنید و URL شبکه اصلی Hedera و آدرس عمومی
EVM کیف پول را وارد کنید. سپس دستور زیر را روی VPS اجرا کنید.

```sh
.venv/bin/python -m tools.check_saucerswap --debug
```

این ابزار قیمت خرید و فروش دقیق حجم HBAR، موجودی، ذخایر استخر و تخمین گس
Relay را گزارش می‌کند. خروجی در `logs/HBAR/` ذخیره می‌شود. هیچ کلید خصوصی
برای این بررسی لازم نیست. اگر Factory نشانی EVM مستعار استخر را برگرداند،
پس از تأیید مستقل تطبیق آن با شناسهٔ `0.0.1462797` از
`--verified-pool-alias` استفاده کنید.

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

بررسی VPS طبق تصمیم مالک پس از پایان همه مراحل توسعه انجام می‌شود. برای
NetSwap، شناسه و بایت‌کد مستقر Router، Factory، استخر و دو توکن باید از مرجع
مستقل بررسی شوند. نشانی قبلی استخر فعلاً نامزد است. قالب فایل شواهد و منابع
در [گزارش NETSWAP-IMPL-001](project/evidence/netswap/NETSWAP-IMPL-001.md)
آمده است.

پس از آماده شدن شواهد، `METIS_RPC_URL`، `METIS_ACCOUNT_ADDRESS` و
`METIS_DEPLOYMENT_FILE` را در `.env` تنظیم کنید. نشانی والت عمومی است.
بررسی فقط‌خواندنی کلید خصوصی نمی‌خواهد.

```sh
.venv/bin/python -m tools.check_netswap
.venv/bin/python -m main_bot --settings hbar.json --metis-settings metis.json
```

برای اجرای مستقل متیس گزینهٔ `--metis-only` را بدهید. تنظیمات نمونهٔ
`metis.json`:

```json
{"amount":"50","profit_threshold":"0.15","interval":10,"enabled":true,"log_level":"INFO","mode":"Simulation"}
```

تغییر فایل فقط با `kill -HUP <worker-pid>` اعمال می‌شود. مقدار، آستانه سود،
فاصله بررسی، وضعیت فعال، سطح لاگ و Simulation قابل RELOAD هستند. RPC، والت،
شواهد استقرار و کلید نیاز به راه‌اندازی دوباره دارند. Normal برای متیس
پذیرفته نمی‌شود. گزارش‌ها در `logs/METIS/` هستند. تخمین L2 در ابزار تشخیص
شامل هزینهٔ L1 نیست.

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
می‌شوند. `KUCOIN_IPV4=1` فقط اتصال KuCoin را به IPv4 محدود می‌کند و نیاز به
راه‌اندازی دوباره دارد. گزارش‌ها در `logs/HBAR/` و `logs/METIS/` هستند.

برآورد ۰٫۱٪ با ارز کسر کارمزد فرضی در ابزار مشاهده به‌وضوح علامت‌گذاری می‌شود.
تأیید نوع حساب، ارز و نحوهٔ گرد کردن کارمزد و وضعیت بازار روی VPS باقی است.
هیچ فرمان Normal یا ارسال سفارش وجود ندارد.
[گزارش تحویل KuCoin](project/evidence/kucoin/KUCOIN-IMPL-001.md)

## HBAR یکپارچه در حالت Simulation

پس از پایان تمام مراحل توسعه، مالک می‌تواند روی VPS از ریشهٔ مخزن Worker
فقط‌خواندنی SaucerSwap و KuCoin را راه‌اندازی کند. ابتدا وابستگی‌ها و تست آفلاین
را طبق بخش بالا اجرا کند. `HEDERA_RPC_URL` و `HEDERA_ACCOUNT_ADDRESS` (نشانی
عمومی EVM) را در `.env` تنظیم کند. برای استخر دارای alias، ابتدا تطبیق مستقل
با قرارداد `0.0.1462797` لازم است و سپس `HEDERA_VERIFIED_POOL_ALIAS` تنظیم می‌شود.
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
RPC، والت، alias و کلیدها نیاز به راه‌اندازی مجدد دارند. با Ctrl-C یا
`kill -TERM <pid>` جریان عمومی و Worker متوقف می‌شوند. لاگ INFO/DEBUG در
`logs/HBAR/arbitrage_bot.log` است. `errors.log` برای خطاها و `trades.log`
برای اجرای تجاری است و Simulation در فایل معاملات چیزی ثبت نمی‌کند.

در نسخهٔ عملیاتی موجود، هزینهٔ کامل بومی و HTS و سیاست واقعی کارمزد حساب KuCoin
تأیید نشده‌اند. `partial_subtotal` مبلغ جزئی و `profit` در صورت هزینهٔ
ناکامل خالی است. نتیجهٔ کمبود موجودی جداگانه گزارش می‌شود. هیچ کلید والت،
امضا یا سفارش در این مسیر استفاده نمی‌شود. بررسی عملی و ارسال خروجی بدون
اطلاعات محرمانه فقط پس از تمام مراحل بر عهدهٔ مالک است.
[گزارش مرحلهٔ ۶](project/evidence/arbitrage/ARB-SIM-IMPL-001.md)

## مرحلهٔ ۷ — اجرای همزمان HBAR و METIS در Simulation

فرمان‌های این بخش فقط برای اجرای فقط‌خواندنی مالک روی VPS، پس از پایان تمام
مراحل توسعه هستند. برای HBAR تنظیمات بخش قبل و برای METIS متغیرهای
`METIS_RPC_URL`، `METIS_ACCOUNT_ADDRESS` و `METIS_DEPLOYMENT_FILE` را تنظیم کنید.
فایل استقرار METIS باید از منابع مستقل تهیه شود. نمونهٔ ساختگی برای استقرار
واقعی استفاده نشود. تنظیمات هر Worker در فایل JSON مستقل است. برای METIS
همان ساختار نمونهٔ HBAR را با `"amount":"50"` استفاده کنید.

```sh
.venv/bin/python -m main_bot --integrated --settings hbar.json --metis-settings metis.json
.venv/bin/python -m main_bot --integrated-metis --metis-settings metis.json
```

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
نمی‌کند. هزینه‌های تأییدنشدهٔ بومی و HTS در Hedera و L1/L2 در Metis به
`partial_subtotal` منجر می‌شوند. سیاست واقعی کارمزد حساب KuCoin همچنان
نیازمند تأیید است.

رزرو آزمایشی فقط در حافظهٔ یک فرایند است. شروع مجدد نیازمند شواهد معتبر و
تعیین تکلیف journalهای قبلی برای هر پذیرش اجرایی آینده است. تکمیل بازیابی
معتبر بین دو بازار و اتصال آن به پذیرش اجرا برای مرحلهٔ ۸ باقی می‌ماند.
Normal غیرفعال است. [شواهد تحویل مرحلهٔ ۷](project/evidence/coordination/WORKER-COORD-IMPL-001.md)
