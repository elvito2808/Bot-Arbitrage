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
