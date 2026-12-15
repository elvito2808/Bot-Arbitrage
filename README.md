# Bot-Arbitrage

## کنترل NetSwap از CLI

**انتخاب Normal برای همهٔ جفت‌های فعال NetSwap اجازهٔ معاملهٔ واقعی می‌دهد.** تأیید دوم یا فایل مجوز وجود ندارد. حالت ذخیره‌شده پس از راه‌اندازی دوباره و بوت هم معتبر است. نمونهٔ نصب روی Dry-Run است. پیش از ارتقا، حالت ذخیره‌شدهٔ نصب قبلی را بررسی کنید. در نسخهٔ قدیمی ممکن بود Normal ذخیره‌شده بدون مجوز جداگانه غیرفعال بماند.

اپراتور مجاز سیستم با دسترسی به مدیریت سرویس و فایل‌های پیکربندی، از مسیر نصب مورد اعتماد اجرا می‌کند.

```sh
cd /opt/metis-bot
.venv/bin/python -m metis_cli
```

- در BOT-ARBITRAGE گزینه‌های ۱ تا ۴ همهٔ سرویس‌های ثبت‌شده را مدیریت می‌کنند. گزینهٔ ۵ منوی NetSwap را باز می‌کند.
- در NETSWAP گزینه‌های ۱ تا ۴ شروع، توقف، راه‌اندازی مجدد و وضعیت هستند. گزینهٔ ۵ تنظیمات هر دو مسیر را نشان می‌دهد. گزینهٔ ۶ حالت مشترک را انتخاب می‌کند. در EXECUTION MODE گزینهٔ ۱ برای Dry-Run، ۲ برای Normal و ۰ برای بازگشت است.
- گزینه‌های ۷ تا ۱۰ کنسول، معاملات، خطاها و سود هستند. گزارش‌های فایل در `/var/lib/metis-bot/logs/METIS/` می‌مانند. سود فرضی از سود واقعی معلوم جداست. سود نامعلوم در جمع سود واقعی وارد نمی‌شود.
- در حالت متوقف، انتخاب ذخیره می‌شود و Start آن را اجرا می‌کند. اگر سرویس در حال اجرا باشد، CLI پیش‌نیازها را بررسی می‌کند، پذیرش معامله را با توقف سرویس می‌بندد، نتیجهٔ توقف و دفتر را زیر قفل بررسی می‌کند، تنظیمات را اتمی ذخیره و سرویس را راه‌اندازی می‌کند.
- در صورت عملیات نامعلوم، حالت عوض نمی‌شود. اگر سرویس متوقف شده باشد، Start در همان Normal ابتدا شناسه‌های قبلی را پیگیری می‌کند. پس از تعیین تکلیف، معاملات جدید می‌توانند از سر گرفته شوند. دفتر را حذف نکنید و سفارش یا تراکنش را مجدداً ارسال نکنید. اگر تنها یک سمت موفق شود، ریسک موقعیت باز باقی است.
- تغییر حجم، آستانه، فعال بودن، زمان‌بندی و سقف زیان از Configuration انجام می‌شود. از `usdc.amount`، `usdc.profit_threshold` و `usdc.enabled` برای مسیر دوم استفاده کنید. تغییر معتبر پس از تعیین تکلیف عملیات جاری اعمال می‌شود. برای بارگذاری دوبارهٔ RPC یا اطلاعات حساب پس از تغییرات مدیریتی از Restart استفاده کنید.

## نصب اولیه و ارتقا

۱. سرویس را هنگام نصب متوقف نگه دارید. از فایل‌های محلی و تمام دفترهای موجود نسخهٔ پشتیبان محافظت‌شده بگیرید. کاربر و گروه سرویس `metis-bot` و محیط مجازی نصب باید وجود داشته باشند. در محل نصب از کد و محیطی استفاده کنید که کاربر غیرمجاز نتواند تغییر دهد. برای نصب اولیه، فایل‌های [نمونهٔ سرویس](examples/metis-service.json) و [موجودی فرضی](examples/paper-balances.json) را به `/etc/metis-bot/service.json` و `balances.json` منتقل کنید. فایل موجود را جایگزین نکنید. در `readonly.env` نشانی عمومی `METIS_ACCOUNT_ADDRESS` را تنظیم کنید. اطلاعات اختیاری فقط‌خواندنی KuCoin را از اطلاعات معاملاتی جدا نگه دارید.

۲. فایل‌های [واحد سرویس](deploy/metis-bot.service) و [tmpfiles](deploy/metis-bot.conf) را با دسترسی مدیر نصب کنید. از نسخهٔ systemd دارای پشتیبانی بارگذاری پوشهٔ Credentials استفاده کنید. فایل‌های تنظیمات باید برای سرویس خواندنی و فقط برای مدیر قابل‌نوشتن باشند.

```sh
sudo install -m 0644 deploy/metis-bot.conf /etc/tmpfiles.d/metis-bot.conf
sudo systemd-tmpfiles --create /etc/tmpfiles.d/metis-bot.conf
sudo install -m 0644 deploy/metis-bot.service /etc/systemd/system/metis-bot.service
sudo systemctl daemon-reload
```

۳. برای Dry-Run پوشهٔ خالی `/etc/metis-bot/credentials` کافی است. برای Normal در همین پوشهٔ محلی با مالک root و مجوز 0700 سه فایل فقط‌خواندنی برای مدیر قرار دهید. از گذاشتن اطلاعات محرمانه در Git، آرگومان فرمان، تاریخچهٔ پوسته یا خروجی CLI خودداری کنید.

| فایل | دادهٔ مورد نیاز |
|---|---|
| `metis-signing-key` | کلید امضای Metis به شکل hex متناظر با نشانی عمومی تنظیم‌شده |
| `kucoin-order` | شیء JSON شامل `key`، `secret`، `passphrase` و `version` رشته‌ای ۳ برای KuCoin Classic Spot، با دسترسی لازم برای خواندن و معامله |
| `kucoin-uid` | UID عددی همان حساب KuCoin |

systemd فایل‌ها را در `CREDENTIALS_DIRECTORY` با پیشوند `account_` به سرویس تحویل می‌دهد. دسترسی به CLI و تنظیمات معادل اختیار معامله است. اپراتور برای بررسی اولیهٔ حساب به دسترسی مدیریتی نیاز دارد.

۴. برای اجرای واقعی، `/etc/metis-bot/journals.json` باید مسیرهای مطلق و پایدار `netswap` و `kucoin` را مشخص کند. نمونهٔ زیر فقط برای نصب تازه و بدون سابقه است.

```json
{
  "netswap": "/var/lib/metis-bot/netswap.sqlite3",
  "kucoin": "/var/lib/metis-bot/kucoin.sqlite3"
}
```

فقط در نصب کاملاً تازه، با سرویس متوقف و پس از اطمینان از نبود هرگونه تاریخچهٔ قبلی، ساخت اولیهٔ جدول‌ها را یک بار انجام دهید. این مرحله هیچ سفارش یا ارتباط شبکه‌ای ندارد. در ارتقا، دفترهای اصلی را حفظ کنید و مسیرها را تغییر ندهید. فایل گمشده را با دفتر خالی جایگزین نکنید.

```sh
sudo -u metis-bot .venv/bin/python - <<'PY'
from pathlib import Path
from dex.netswap.execution import Journal
from dex.netswap.journal import NetSwapJournal
from kucoin.orders import Orders
from execution_journal import execution_ownership, service_ownership
import json
import os

os.umask(0o077)
state = Path("/var/lib/metis-bot")
with service_ownership(state), execution_ownership():
    paths = json.loads(Path("/etc/metis-bot/journals.json").read_text())
    if set(paths) != {"netswap", "kucoin"} or len(set(paths.values())) != 2:
        raise SystemExit("Check journal paths")
    if any(Path(p).parent != state or Path(p).exists() for p in paths.values()):
        raise SystemExit("Existing history or unexpected path")
    for path in paths.values():
        Path(path).touch(mode=0o600, exist_ok=False)
    Journal(paths["netswap"])
    Orders(paths["kucoin"], None, None)
    NetSwapJournal(paths)
PY
```

در صورت خطای حساب، دفتر یا مجوز دسترسی، علت را از CLI و Error Log بررسی کنید. کنترل محلی تطابق کلید و قالب حساب نمی‌تواند اعتبار API، وضعیت واقعی Allowance، دسترسی شبکه یا نهایی‌شدن تراکنش را اثبات کند. هیچ Approval خودکاری انجام نمی‌شود.

## رفتار دو مسیر

- هر دو جهت NetSwap METIS/m.USDT و METIS/m.USDC در برابر KuCoin METIS/USDT؛ حجم پیش‌فرض 50، آستانه 0.15 USDT، چرخه و retry پنج ثانیه، اعتبار قیمت ده ثانیه، تازه‌سازی موجودی 1800 ثانیه.
- مدل هزینه مصوب: KuCoin 0.1% در USDT، NetSwap/Metis مجموع 0.3% شامل هزینه استخر؛ استیبل‌کوین 1:1. سود Dry-Run فرضی است. هر سمت اجرای واقعی فقط یک تلاش دارد.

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

آزمون‌ها پس از مسدود شدن `socket` و `socketpair` شروع می‌شوند. [گزارش تغییرات و نتایج](project/evidence/CLI-NORMAL-SIMPLIFY-001.md)

## سازگاری و کنترل اجرا

فرمان systemd و مسیرهای فایل سرویس تغییری نکرده‌اند. سرویس فقط موجودی‌های فعال را از فایل‌های فرضی چندصرافی می‌خواند. فایل اصلی بازنویسی نمی‌شود. در صورت وجود `journals.json`، کلیدهای مورد انتظار `netswap` و `kucoin` هستند. دفتر نامعتبر مانع شروع است. عملیات حل‌نشده فقط در Normal با شناسهٔ اصلی پیگیری می‌شود و شروع Dry-Run را مسدود می‌کند. پیش از هر تغییر در فهرست دفترها، مالک باید تاریخچهٔ قبلی و عملیات باز را بررسی کند. هیچ دفتر یا پایگاه داده‌ای را برای عبور از این کنترل حذف نکنید.

نشانی پیش‌فرض RPC در `dex/netswap/config.py` است. نمونهٔ جایگزینی در فایل محلی و خارج از Git به نام `rpc.local.toml` در ریشهٔ مخزن

```toml
[rpc]
metis = "https://andromeda.metis.io/?owner=1088"
```

## METIS dual-pair Dry-Run service

The production-development Dry-Run entry point is `python -m metis_service`, under the existing metis-bot systemd unit. Use `python -m metis_cli` for local controls. The legacy Simulation commands use a separate pricing and reporting path. Use the service for dual-pair verification.

Copy the pair controls from [examples/metis-service.json](examples/metis-service.json). Top-level `enabled`, `amount` and `profit_threshold` control METIS/m.USDT. The same fields under `usdc` control METIS/m.USDC. An existing service file without `usdc` keeps its single-pair behavior. Menu 5 → 5 accepts fields such as `usdc.amount` and `usdc.enabled`. Set each starting paper balance independently under NetSwap in [examples/paper-balances.json](examples/paper-balances.json). Both routes share wallet METIS and the KuCoin Classic inventory.

The [owner fee and execution notes](project/evidence/METIS-OWNER-SIMPLIFY-001.md) supersede earlier METIS fee, verifier and retry instructions. Both pairs work without a deployment manifest. Dry-Run uses hypothetical balances and fixed cost assumptions of 0.1% KuCoin in USDT and 0.3% aggregate NetSwap/Metis including embedded pool fees. Menu 5 → 10 separates paper results from actual history. Selecting Normal in the NetSwap menu enables real trading for all active routes after the technical checks pass. Each leg has one submission attempt. One-sided execution leaves exposure and triggers a balance refresh.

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
