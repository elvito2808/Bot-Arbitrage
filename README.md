# Bot-Arbitrage — نسخه نهایی

**FINAL-OWNER-ACCEPT-001 — 2026-12-15**

نسخه اجرایی پذیرفته‌شده مالک: `86db6258262cb2e945e87b22443304817f1d754c`. [PR #13](https://github.com/elvito2808/Bot-Arbitrage/pull/13) در main ادغام شد. توسعه محدوده فعلی METIS پایان یافت. Normal غیرفعال است.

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

در تحویل قبلی ۲۳۰ آزمون آفلاین طبق گزارش Codex؛ مالک اجرای VPS و قالب نهایی را در 15 دسامبر تأیید کرد. گزارش کنترلر پیش از ارتقا 39.590406 USDT سود فرضی بود. معاملات واقعی آزموده نشده‌اند. [تصمیم مصوب هزینه و اجرا](project/evidence/METIS-OWNER-SIMPLIFY-001.md) و [نقشه راه](ROADMAP.md).

## ساختار فعلی و آزمون آفلاین

تنها DEX فعال، NetSwap است. تنظیمات، قراردادها، قیمت‌گذاری، اجرای سفارش، کنترل nonce و Workerهای متیس در [dex/netswap](dex/netswap) هستند. چرخهٔ عمومی Worker، ارتباط خواندنی RPC، مدیریت موجودی و قفل اجرای فرایند مشترک‌اند. [قانون دائمی استقلال DEXها](ROADMAP.md#dex-independence-001) برای همهٔ تغییرات بعدی الزامی است.

روی Linux به Python 3.12، ماژول `venv` و برای آزمون آفلاین به
`libseccomp.so.2` (بستهٔ `libseccomp2` در Debian/Ubuntu) نیاز دارید.
در ریشهٔ مخزن اجرا کنید.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp -n .env.example .env
cp -n examples/metis.json metis.json
```

نشانی عمومی کیف پول را در `METIS_ACCOUNT_ADDRESS` بگذارید. برای اجرای آزمون‌ها نیازی به کیف پول، اتصال شبکه یا فایل محلی نیست. از ریشهٔ مخزن با محیط مجازی فعال اجرا کنید.

```sh
. .venv/bin/activate
python tools/run_offline_tests.py
```

آزمون‌ها پس از مسدود شدن `socket` و `socketpair` شروع می‌شوند. [گزارش تغییرات و نتایج](project/evidence/REMOVE-SAUCERSWAP-001.md)

## سازگاری و کنترل اجرا

فرمان systemd و مسیرهای فایل سرویس تغییری نکرده‌اند. سرویس فقط موجودی‌های فعال را از فایل‌های فرضی چندصرافی می‌خواند. فایل اصلی بازنویسی نمی‌شود. در صورت وجود `journals.json`، کلیدهای مورد انتظار `netswap` و `kucoin` هستند. دفتر اضافه، ناقص یا حل‌نشده مانع شروع است. پیش از هر تغییر در فهرست دفترها، مالک باید تاریخچهٔ قبلی و عملیات باز را بررسی کند. هیچ دفتر یا پایگاه داده‌ای را برای عبور از این کنترل حذف نکنید.

نشانی پیش‌فرض RPC در `dex/netswap/config.py` است. نمونهٔ جایگزینی در فایل محلی و خارج از Git به نام `rpc.local.toml` در ریشهٔ مخزن

```toml
[rpc]
metis = "https://andromeda.metis.io/?owner=1088"
```

## METIS dual-pair Dry-Run service

The production-development Dry-Run entry point is `python -m metis_service`, under the existing metis-bot systemd unit. Use `python -m metis_cli` for local controls. The legacy Simulation commands use a separate pricing and reporting path. Use the service for dual-pair verification.

Copy the pair controls from [examples/metis-service.json](examples/metis-service.json). Top-level `enabled`, `amount` and `profit_threshold` control METIS/m.USDT. The same fields under `usdc` control METIS/m.USDC. An existing service file without `usdc` keeps its single-pair behavior. Menu 5 → 5 accepts fields such as `usdc.amount` and `usdc.enabled`. Set each starting paper balance independently under NetSwap in [examples/paper-balances.json](examples/paper-balances.json). Both routes share wallet METIS and the KuCoin Classic inventory.

The [current owner override and operating notes](project/evidence/METIS-OWNER-SIMPLIFY-001.md) supersede earlier METIS fee, verifier and retry instructions. Both pairs work without a deployment manifest. Dry-Run uses hypothetical balances and fixed cost assumptions of 0.1% KuCoin in USDT and 0.3% aggregate NetSwap/Metis including embedded pool fees. Menu 5 → 10 separates paper results from actual history. Normal requires separate owner authorization and stays inactive. Each leg has one submission attempt. One-sided execution leaves exposure and triggers a balance refresh.

## ابزارهای جداگانهٔ Simulation

فرمان‌های بعدی برای بررسی خواندنی مالک روی VPS هستند و از شبکه استفاده می‌کنند. تنظیمات `examples/metis.json` و مسیر تک‌جفتی Simulation مستقل از سرویس دو‌جفتی Dry-Run هستند. فایل `metis.json` در مثال‌ها از روی نمونه ساخته شده است.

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

```sh
.venv/bin/python -m tools.check_kucoin
.venv/bin/python -m kucoin --metis-settings metis.json
```

برای موجودی حساب فقط از کلید خواندنی General با گزینهٔ `--balances` در ابزار KuCoin یا `--kucoin-balances` در Simulation استفاده کنید. گزارش‌ها در `logs/METIS/` هستند.

## آزمون ۲۴ساعتهٔ Simulation

این ابزار METIS را با حجم پیش‌فرض ۵۰ و آستانهٔ Worker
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


برای مرور سوابق قدیمی، [راهنمای بایگانی‌شده در Git](https://github.com/elvito2808/Bot-Arbitrage/blob/b00069ffa4429d60ffd9fabbe381d562a234fff5/README.md) و [شواهد تحویل‌ها](project/evidence) را ببینید.
