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
